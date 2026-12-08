"""Demo data in the database .env points at — which may be the LIVE one.

    python scripts/demo.py add       # demo customers, orders and staff
    python scripts/demo.py remove    # deletes exactly those, nothing else
    python scripts/demo.py status    # how many demo rows exist
    (any of them with --env-file PATH to use another env file)

Unlike scripts/seed.py this deliberately works against Supabase, so it is
built to be unmistakable and fully reversible:

  * every customer and staff name starts with "DEMO-", and that prefix is the
    only thing `remove` matches on;
  * `add` refuses if demo rows already exist;
  * `remove` deletes demo orders (with their status history and received
    items), demo customers and demo staff. A demo staff member that a REAL
    order or a real status change refers to is deactivated instead of
    deleted, so real history is never broken;
  * if no orders at all remain afterwards, the order-number counter is reset
    so her first real order is B-1.

Demo logins (name, PIN): "DEMO-Suresh" 2222 cutting master,
"DEMO-Padma" 3333 worker, "DEMO-Razia" 4444 worker. No demo owner: the owner
logs in with APP_PASSWORD. Anyone who knows these PINs can log in to the live
site until `remove` runs. PINs are salted with SESSION_SECRET from .env, so
they only work on Render if its SESSION_SECRET is the same.
"""
import asyncio
import os
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import asyncpg  # noqa: E402

from scripts.localdb import read_env_file  # noqa: E402

P = "DEMO-"  # the one marker remove relies on. A hyphen, not a space: the cutting
# screen shows only the first word of a name, and "DEMO" alone tells him nothing.
STAFF = [("Suresh", "cutting_master", "2222"), ("Padma", "worker", "3333"),
         ("Razia", "worker", "4444")]

# name, phone, garments, fabric, days until promised, status, payment,
# advance, total, assigned to, cut?, off-site?, things handed over
ORDERS = [
    ("Lakshmi Prasanna", "9000000001", "2 blouses, princess cut", "customer", -3,
     "not_done", "part_paid", "300", "900", "Padma", True, False, ["fabric", "reference blouse"]),
    ("Fatima Begum", "9000000002", "salwar suit with piping", "shop", -1,
     "not_done", "part_paid", "500", "1400", None, False, False, []),
    ("Anjali Sharma", "9000000003", "lehenga with can-can", "both", 1,
     "not_done", "part_paid", "2000", "5500", "Suresh", True, True, ["lehenga fabric", "dupatta"]),
    ("Swathi Reddy", "9000000004", "kurta alteration, take in 1 inch", "customer", 2,
     "not_done", "unpaid", "0", "250", "Padma", False, False, ["kurta"]),
    ("Meena Kumari", "9000000005", "3 blouses with boat neck", "customer", 6,
     "not_done", "part_paid", "500", "1650", "Razia", False, False, ["fabric"]),
    ("Sravani Rao", "9000000006", "pattu langa for daughter", "customer", 9,
     "not_done", "unpaid", "0", "1800", None, False, False, ["pattu fabric"]),
    ("Priya Reddy", "9000000007", "saree falls and pico", "customer", 0,
     "done", "part_paid", "100", "300", "Razia", True, False, ["saree"]),
    ("Kavya Reddy", "9000000007", "half-saree", "customer", -5,
     "collected", "part_paid", "1000", "2800", "Padma", True, False, ["fabric"]),
    ("Rukhsana Khan", "9000000008", "anarkali", "shop", -9,
     "collected", "settled", "3200", "3200", "Razia", True, False, []),
]


def target(dsn: str) -> str:
    host = urlsplit(dsn).hostname or "?"
    return f"{host}{'  (LIVE Supabase)' if 'supabase' in host else ''}"


async def counts(c) -> dict:
    return {
        "customers": await c.fetchval("select count(*) from customers where name like $1", P + "%"),
        "orders": await c.fetchval(
            "select count(*) from orders o join customers cu on cu.id = o.customer_id "
            "where cu.name like $1", P + "%"),
        "staff": await c.fetchval(
            "select count(*) from staff where name like $1 and active", P + "%"),
        "real orders": await c.fetchval(
            "select count(*) from orders o join customers cu on cu.id = o.customer_id "
            "where cu.name not like $1", P + "%"),
    }


async def add(c) -> None:
    from app.auth import hash_pin  # after SESSION_SECRET is set from .env

    have = await counts(c)
    if have["customers"] or have["staff"]:
        raise SystemExit(f"Demo data already there ({have}). Run `remove` first.")
    today, now = date.today(), datetime.now(timezone.utc)
    async with c.transaction():
        staff = {}
        for name, role, pin in STAFF:
            staff[name] = await c.fetchval(
                "insert into staff (name, role, pin_hash) values ($1, $2::staff_role, $3) "
                "returning id", P + name, role, hash_pin(pin))
        customers = {}
        for (cname, phone, garments, fabric, days, status, payment, adv, total,
             who, cut, away, handed) in ORDERS:
            cid = customers.get(cname) or await c.fetchval(
                "insert into customers (name, phone, notes) values ($1, $2, $3) returning id",
                P + cname, phone, "demo data — scripts/demo.py remove")
            customers[cname] = cid
            oid = await c.fetchval(
                """insert into orders (order_no, customer_id, garments, fabric, promised_date,
                       payment, advance_paid, total_amount, assigned_to, with_whom,
                       cut_at, cut_by, off_site, off_site_since, created_at)
                   values (next_order_no(), $1, $2, $3::fabric_source, $4, $5::payment_state,
                           $6, $7, $8, $9, $10, $11, $12, $13, $14)
                   returning id""",
                cid, garments, fabric, today + timedelta(days=days), payment,
                Decimal(adv), Decimal(total), staff.get(who), P + who if who else None,
                now - timedelta(days=2) if cut else None, staff["Suresh"] if cut else None,
                away, now - timedelta(days=3) if away else None,
                now - timedelta(days=10 - min(days, 9)))
            for kind in handed:
                await c.execute("insert into received_items (order_id, kind, returned_at) "
                                "values ($1, $2, $3)",
                                oid, kind, now if status == "collected" else None)
            for step in {"not_done": [], "done": ["done"],
                         "collected": ["done", "collected"]}[status]:
                await c.execute("update orders set status = $2::order_status where id = $1",
                                oid, step)
            if status != "not_done":
                await c.execute("update orders set ready_notified_at = $2 where id = $1", oid, now)
    print(f"added {len(customers)} demo customers, {len(ORDERS)} orders, {len(STAFF)} staff")


async def remove(c) -> None:
    async with c.transaction():
        demo_orders = "select o.id from orders o join customers cu on cu.id = o.customer_id " \
                      "where cu.name like $1"
        # status_log and received_items go with their orders (on delete cascade)
        n_orders = await c.fetchval(
            f"with d as (delete from orders where id in ({demo_orders}) returning 1) "
            "select count(*) from d", P + "%")
        n_cust = await c.fetchval(  # measurement_slips cascade with the customer
            "with d as (delete from customers where name like $1 returning 1) "
            "select count(*) from d", P + "%")
        # demo staff still referred to by anything real: keep the row, switch it off
        kept = await c.fetch(
            """update staff s set active = false
               where s.name like $1 and (
                 exists (select 1 from orders o where o.assigned_to = s.id or o.cut_by = s.id)
                 or exists (select 1 from status_log l where l.by_staff = s.id))
               returning s.name""", P + "%")
        n_staff = await c.fetchval(
            """with d as (delete from staff s where s.name like $1
                 and not exists (select 1 from orders o where o.assigned_to = s.id or o.cut_by = s.id)
                 and not exists (select 1 from status_log l where l.by_staff = s.id)
                 returning 1) select count(*) from d""", P + "%")
        reset = not await c.fetchval("select exists (select 1 from orders)")
        if reset:
            await c.execute("alter sequence order_no_seq restart with 1")
    print(f"removed {n_orders} demo orders, {n_cust} demo customers, {n_staff} demo staff")
    if kept:
        print("deactivated (real orders refer to them, so not deleted): "
              + ", ".join(r["name"] for r in kept))
    print("no orders left: order numbers restart at B-1" if reset else
          "real orders exist: order numbering left as is")


async def main(cmd: str, env_file: pathlib.Path) -> None:
    env = read_env_file(env_file)
    dsn = env.get("DATABASE_URL", "")
    if not dsn:
        raise SystemExit("No DATABASE_URL in .env")
    for k in ("SESSION_SECRET", "APP_PASSWORD"):
        if k in env:
            os.environ[k] = env[k]
    print(f"database: {target(dsn)}")
    c = await asyncpg.connect(dsn, statement_cache_size=0, timeout=20)
    try:
        if cmd == "add":
            await add(c)
        elif cmd == "remove":
            await remove(c)
        print("now:", await counts(c))
    finally:
        await c.close()


if __name__ == "__main__":
    args = sys.argv[1:]
    env_file = ROOT / ".env"
    if "--env-file" in args:
        i = args.index("--env-file")
        env_file = pathlib.Path(args[i + 1])
        del args[i:i + 2]
    if len(args) != 1 or args[0] not in ("add", "remove", "status"):
        raise SystemExit(__doc__)
    asyncio.run(main(args[0], env_file))
