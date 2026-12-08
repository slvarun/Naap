"""Permission boundaries. The question is not what the menu shows —
it is what happens when someone types the URL directly.

    python -m tests.perm_test

Starts from an empty test database and puts in exactly the people and
orders below, so every check is about known data.
"""
from datetime import date, timedelta
from decimal import Decimal

from tests.common import Checks, prepare, query

STAFF = [  # name, role, PIN
    ("Amma", "owner", "1111"),
    ("Suresh", "cutting_master", "2222"),
    ("Padma", "worker", "3333"),
    ("Razia", "worker", "4444"),
]
CUSTOMERS = [  # full name, phone, garments, assigned to, total
    ("Priya Reddy", "9876543210", "2 blouses", "Padma", "650"),
    ("Mrs Rao", "9848012345", "saree falls and pico", "Razia", "300"),
    ("Sunitha Varma", "9848067890", "lehenga", None, "4200"),
]


async def shop(conn):
    from app.auth import hash_pin  # after prepare() has set SESSION_SECRET
    ids = {}
    for name, role, pin in STAFF:
        ids[name] = await conn.fetchval(
            "insert into staff (name, role, pin_hash) values ($1, $2::staff_role, $3) returning id",
            name, role, hash_pin(pin),
        )
    for i, (cname, phone, garments, who, total) in enumerate(CUSTOMERS):
        cid = await conn.fetchval(
            "insert into customers (name, phone) values ($1, $2) returning id", cname, phone
        )
        await conn.execute(
            """insert into orders (order_no, customer_id, garments, promised_date,
                                   advance_paid, total_amount, assigned_to, with_whom)
               values (next_order_no(), $1, $2, $3, $4, $5, $6, $7)""",
            cid, garments, date.today() + timedelta(days=3 + i), Decimal("100"),
            Decimal(total), ids.get(who), who,
        )


prepare(app_password="ownerpass", session_secret="abcdefghijklmnopqrstuvwxyz0123456789",
        fixture=shop)

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

check = Checks()

OID = str(query("select id from orders where status='not_done' order by order_no limit 1"))
ONO = query("select order_no from orders where id = $1::uuid", OID)
MINE = str(query("""select o.id from orders o join staff s on s.id=o.assigned_to
                    where lower(s.name)='padma' and o.status='not_done' limit 1"""))
THEIRS = str(query("""select o.id from orders o join staff s on s.id=o.assigned_to
                      where lower(s.name)='razia' and o.status='not_done' limit 1"""))


def login(c, name, pin):
    return c.post("/login", data={"name": name, "pin": pin}, follow_redirects=False)


OWNER_ONLY = ["/customers?q=a", "/customers/suggest?phone=9876", "/outstanding", "/new",
              "/staff", f"/orders/{OID}", f"/orders/{OID}/message", f"/orders/{OID}/photos",
              f"/orders/{OID}/edit", f"/orders/{OID}/delete"]
CUTTER_OK = ["/cutting"]

with TestClient(app, base_url="https://testserver") as c:
    print("\nlanding page per role")
    login(c, "Amma", "1111")
    r = c.get("/", follow_redirects=False)
    check("owner lands on the board", r.status_code == 200 and ONO in r.text)
    c.get("/logout")

    login(c, "Suresh", "2222")
    r = c.get("/", follow_redirects=False)
    check("cutting master redirected to /cutting", r.headers.get("location") == "/cutting")
    c.get("/logout")

    login(c, "Padma", "3333")
    r = c.get("/", follow_redirects=False)
    check("worker redirected to /mine", r.headers.get("location") == "/mine")

    print("\nworker typing owner URLs directly")
    for path in OWNER_ONLY:
        r = c.get(path, follow_redirects=False)
        check(f"worker blocked from {path.split('?')[0]}",
              r.status_code == 303 and r.headers.get("location") == "/", r.status_code)
    r = c.post(f"/orders/{OID}/payment", data={"payment": "settled"}, follow_redirects=False)
    check("worker cannot change payment", r.headers.get("location") == "/")
    r = c.get("/cutting", follow_redirects=False)
    check("worker blocked from the cutting queue", r.headers.get("location") == "/")

    print("\nwhat a worker actually sees")
    r = c.get("/mine")
    check("worker sees their own work", r.status_code == 200 and "2 blouses" in r.text)
    check("no customer name on the worker screen",
          "Priya" not in r.text and "Mrs Rao" not in r.text and "Sunitha" not in r.text)
    check("no phone number", "98480" not in r.text and "9876543210" not in r.text)
    check("no money anywhere", "₹" not in r.text)
    c.get("/logout")

    print("\ncutting master")
    login(c, "Suresh", "2222")
    r = c.get("/cutting")
    check("can see the cutting queue", r.status_code == 200)
    check("sees first names only", "Priya" in r.text and "Reddy" not in r.text)
    check("no phone numbers", "9876543210" not in r.text)
    check("no money", "₹" not in r.text)
    for path in OWNER_ONLY:
        r = c.get(path, follow_redirects=False)
        check(f"cutter blocked from {path.split('?')[0]}",
              r.status_code == 303 and r.headers.get("location") == "/", r.status_code)
    r = c.post(f"/orders/{OID}/cut", follow_redirects=False)
    check("cutter can mark something cut", r.status_code == 303)
    c.get("/logout")

    print("\nworker moving status — only their own, never collected")
    c.get("/logout"); login(c, "Padma", "3333")

    r = c.post(f"/orders/{MINE}/status", data={"status": "done"}, follow_redirects=False)
    check("worker can finish their own order", r.headers.get("location") == "/mine")
    r = c.get("/mine")
    check("it shows as done on their screen", "Not finished after all" in r.text)

    r = c.post(f"/orders/{THEIRS}/status", data={"status": "done"}, follow_redirects=False)
    check("worker cannot touch someone else's order", r.headers.get("location") == "/mine")
    check("and it really did not change",
          query("select status::text from orders where id=$1::uuid", THEIRS) == "not_done")

    r = c.post(f"/orders/{MINE}/status", data={"status": "collected"}, follow_redirects=False)
    check("worker cannot mark collected", r.headers.get("location") == "/mine")
    r = c.post(f"/orders/{MINE}/offsite", data={"off": "1"}, follow_redirects=False)
    check("worker cannot send things off-site", r.headers.get("location") == "/")

    print("\noff-site, cutting master")
    c.get("/logout"); login(c, "Suresh", "2222")
    r = c.post(f"/orders/{THEIRS}/offsite", data={"off": "1"}, follow_redirects=False)
    check("cutter can take work away", r.status_code == 303)
    c.get("/logout"); login(c, "", "ownerpass")
    r = c.get("/")
    check("owner board shows what left the building", "Away from the shop" in r.text)

    print("\nbad credentials")
    r = login(c, "Padma", "9999")
    check("wrong PIN rejected", r.status_code == 401)
    r = login(c, "Nobody", "3333")
    check("unknown name rejected", r.status_code == 401)
    r = c.post("/login", data={"name": "", "pin": "ownerpass"}, follow_redirects=False)
    check("owner master password still works", r.status_code == 303)

print("\nediting is the owner's, and stays hers in History")
EDITME = str(query("""select o.id from orders o join staff s on s.id = o.assigned_to
                      where lower(s.name) = 'razia' limit 1"""))
with TestClient(app, base_url="https://testserver") as c:
    login(c, "Razia", "4444")
    r = c.post(f"/orders/{EDITME}/edit", data={"garments": "hacked", "promised_date": "2030-01-01"},
               follow_redirects=False)
    check("worker cannot post an edit", r.status_code == 303 and r.headers.get("location") == "/")
    c.get("/logout"); login(c, "Suresh", "2222")
    r = c.post(f"/orders/{EDITME}/edit", data={"garments": "hacked", "promised_date": "2030-01-01"},
               follow_redirects=False)
    check("cutter cannot post an edit", r.headers.get("location") == "/")
    check("and nothing changed", query("select garments from orders where id = $1::uuid", EDITME) != "hacked")
    no = query("select order_no from orders where id = $1::uuid", EDITME)
    r = c.post(f"/orders/{EDITME}/delete", data={"confirm_no": no}, follow_redirects=False)
    check("cutter cannot delete an order", r.headers.get("location") == "/")
    c.get("/logout"); login(c, "Razia", "4444")
    r = c.post(f"/orders/{EDITME}/delete", data={"confirm_no": no}, follow_redirects=False)
    check("worker cannot delete an order", r.headers.get("location") == "/")
    check("and it still exists", query("select count(*) from orders where id = $1::uuid", EDITME) == 1)
    c.get("/logout"); login(c, "Suresh", "2222")
    c.get("/logout"); login(c, "Amma", "1111")
    g = query("select garments from orders where id = $1::uuid", EDITME)
    d = str(query("select promised_date + 1 from orders where id = $1::uuid", EDITME))
    c.post(f"/orders/{EDITME}/edit", data={"customer_action": "keep", "garments": g, "promised_date": d,
           "fabric": "customer", "with_whom": "Razia", "advance_paid": "100", "total_amount": "300",
           "payment": "unpaid"})
    c.get("/logout"); login(c, "Razia", "4444")
    c.post(f"/orders/{EDITME}/status", data={"status": "done"})
    check("worker's tap is stamped with the worker", query(
        "select count(*) from status_log where order_id = $1::uuid and source <> 'edit' and by_staff is not null",
        EDITME) >= 1)
    check("owner's edit is never stamped as the worker's", query(
        "select count(*) from status_log where order_id = $1::uuid and source = 'edit' and by_staff is not null",
        EDITME) == 0 and query(
        "select count(*) from status_log where order_id = $1::uuid and source = 'edit'", EDITME) == 1)

print("\nthe sign-in cookie stays Secure except phone testing on the home Wi-Fi")
from app import config  # noqa: E402


def cookie_flags(base, lan):
    config.LAN_TESTING = lan
    with TestClient(app, base_url=base) as cc:
        r = cc.post("/login", data={"name": "", "pin": "ownerpass"}, follow_redirects=False)
    return r.headers.get("set-cookie", "").lower()


try:
    check("Secure by default, even over http", "secure" in cookie_flags("http://192.168.1.5", False))
    check("LAN_TESTING: no Secure on a home-network address",
          "s=" in cookie_flags("http://192.168.1.5", True)
          and "secure" not in cookie_flags("http://192.168.1.5", True))
    check("LAN_TESTING never weakens a public host",
          "secure" in cookie_flags("http://naap.onrender.com", True))
    check("LAN_TESTING never weakens https", "secure" in cookie_flags("https://192.168.1.5", True))
finally:
    config.LAN_TESTING = False

check.finish()
