"""Fill the local dev database with a small, believable shop.

    python -m scripts.seed            # refuses if there are already orders
    python -m scripts.seed --reset    # empties the dev database first

Dates are relative to today, so the board always shows something overdue,
something due soon, something ready, something collected-but-unpaid, and
one order that has left the building.

Sign in: the owner with APP_PASSWORD. Suresh (cutting master), Padma and
Razia (workers) each get a sign-in link, printed at the end: open one in a
browser and tap "Open on this phone". Each works once.

No measurement slips: those are photographs in the Supabase bucket, and a
fake key would only produce broken images.
"""
import asyncio
import os
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import asyncpg

from scripts.localdb import DEV_DSN, db_name, load_env_file, refuse_unless_local
from scripts.migrate import migrate

STAFF = [("Amma", "owner"), ("Suresh", "cutting_master"), ("Padma", "worker"), ("Razia", "worker")]

# name, phone, garments, fabric, days until promised, status, payment,
# advance, total, assigned to, cut?, things handed over
ORDERS = [
    ("Lakshmi Prasanna", "9848022338", "2 blouses, princess cut", "customer", -2,
     "not_done", "part_paid", "300", "900", "Padma", True,
     ["fabric", "reference blouse"]),
    ("Fatima Begum", "9000112233", "salwar suit", "shop", -1,
     "not_done", "part_paid", "500", "1200", None, False, []),
    ("Anjali Sharma", "9963445566", "lehenga with can-can", "both", 1,
     "not_done", "part_paid", "2000", "5500", "Suresh", True,
     ["lehenga fabric", "dupatta"]),
    ("Swathi Reddy", "9701234567", "kurta alteration — take in 1 inch", "customer", 2,
     "not_done", "unpaid", "0", "250", "Padma", False, ["kurta"]),
    ("Meena Kumari", "9848011223", "3 blouses", "customer", 6,
     "not_done", "part_paid", "500", "1500", "Razia", False, ["fabric"]),
    # mother and daughter on one phone number
    ("Priya Reddy", "9876543210", "saree falls and pico", "customer", 0,
     "done", "part_paid", "100", "300", "Razia", True, ["saree"]),
    ("Kavya Reddy", "9876543210", "half-saree", "customer", -5,
     "collected", "part_paid", "1000", "2800", "Padma", True, ["fabric"]),
    ("Rukhsana Khan", "9123456780", "anarkali", "shop", -9,
     "collected", "settled", "3200", "3200", "Razia", True, []),
]


async def seed(dsn: str, reset: bool) -> None:
    from app.links import token_hash
    import secrets

    await migrate(dsn, quiet=True)
    conn = await asyncpg.connect(dsn)
    try:
        if await conn.fetchval("select count(*) from orders") and not reset:
            raise SystemExit(f"{db_name(dsn)} already has orders. "
                             "Run with --reset to empty it and seed again.")
        today = date.today()
        now = datetime.now(timezone.utc)
        async with conn.transaction():
            await conn.execute("truncate status_log, received_items, measurement_slips, "
                               "orders, customers, staff restart identity cascade")
            await conn.execute("alter sequence order_no_seq restart with 1")

            staff = {}
            made = []
            for name, role in STAFF:
                staff[name] = await conn.fetchval(
                    "insert into staff (name, role, pin_hash) values ($1, $2::staff_role, 'x') "
                    "returning id", name, role)
                if role != "owner":
                    token = secrets.token_urlsafe(24)
                    await conn.execute(
                        "insert into staff_links (staff_id, token_hash, token) values ($1, $2, $3)",
                        staff[name], token_hash(token), token)
                    made.append((name, token))

            customers = {}
            for (cname, phone, garments, fabric, days, status, payment, adv, total,
                 who, cut, handed) in ORDERS:
                cid = customers.get(cname) or await conn.fetchval(
                    "insert into customers (name, phone) values ($1, $2) returning id",
                    cname, phone)
                customers[cname] = cid
                oid = await conn.fetchval(
                    """insert into orders (order_no, customer_id, garments, fabric,
                           promised_date, payment, advance_paid, total_amount,
                           assigned_to, with_whom, cut_at, cut_by, created_at)
                       values (next_order_no(), $1, $2, $3::fabric_source, $4,
                               $5::payment_state, $6, $7, $8, $9, $10, $11, $12)
                       returning id""",
                    cid, garments, fabric, today + timedelta(days=days), payment,
                    Decimal(adv), Decimal(total), staff.get(who), who,
                    now - timedelta(days=2) if cut else None,
                    staff["Suresh"] if cut else None,
                    now - timedelta(days=10 - min(days, 9)),
                )
                for kind in handed:
                    await conn.execute(
                        "insert into received_items (order_id, kind, returned_at) "
                        "values ($1, $2, $3)",
                        oid, kind, now if status == "collected" else None)
                # walk the status forward so the trigger writes the history
                path = {"not_done": [], "done": ["done"], "collected": ["done", "collected"]}
                for step in path[status]:
                    await conn.execute(
                        "update orders set status = $2::order_status where id = $1", oid, step)
                if status != "not_done":
                    await conn.execute(
                        "update orders set ready_notified_at = $2 where id = $1", oid, now)
    finally:
        await conn.close()

    print(f"seeded {db_name(dsn)}: {len(STAFF)} staff, {len(customers)} customers, "
          f"{len(ORDERS)} orders")
    for name, token in made:
        print(f"  {name}: http://localhost:8000/join/{token}")


def main() -> None:
    load_env_file()
    dsn = os.environ.get("DATABASE_URL", DEV_DSN)
    os.environ["DATABASE_URL"] = dsn
    refuse_unless_local(dsn, "The seed empties and refills the database.")
    asyncio.run(seed(dsn, reset="--reset" in sys.argv))


if __name__ == "__main__":
    main()
