"""Permission boundaries. The question is not what the menu shows —
it is what happens when someone types the URL directly.

    python -m tests.perm_test

Starts from an empty test database and puts in exactly the people and
orders below, so every check is about known data.
"""
from datetime import timedelta
from decimal import Decimal

from tests.common import Checks, prepare, query, sign_in

STAFF = [  # name, role. The owner signs in with the shop password, the rest with links.
    ("Amma", "owner"),
    ("Suresh", "cutting_master"),
    ("Padma", "worker"),
    ("Razia", "worker"),
]
CUSTOMERS = [  # full name, phone, garments, assigned to, total
    ("Priya Reddy", "9876543210", "2 blouses", "Padma", "650"),
    ("Mrs Rao", "9848012345", "saree falls and pico", "Razia", "300"),
    ("Sunitha Varma", "9848067890", "lehenga", None, "4200"),
]


async def shop(conn):
    from app.web import shop_today
    ids = {}
    for name, role in STAFF:
        ids[name] = await conn.fetchval(
            "insert into staff (name, role, pin_hash) values ($1, $2::staff_role, 'x') returning id",
            name, role,
        )
    for i, (cname, phone, garments, who, total) in enumerate(CUSTOMERS):
        cid = await conn.fetchval(
            "insert into customers (name, phone) values ($1, $2) returning id", cname, phone
        )
        await conn.execute(
            """insert into orders (order_no, customer_id, garments, promised_date,
                                   advance_paid, total_amount, assigned_to, with_whom)
               values (next_order_no(), $1, $2, $3, $4, $5, $6, $7)""",
            cid, garments, shop_today() + timedelta(days=3 + i), Decimal("100"),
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


def login(c, name, password=""):
    """The owner by shop password (name ""); anyone else by a new link."""
    return sign_in(c, name, password)


OWNER_ONLY = ["/customers?q=a", "/customers/suggest?phone=9876", "/outstanding", "/new",
              "/staff", f"/orders/{OID}", f"/orders/{OID}/message", f"/orders/{OID}/photos",
              f"/orders/{OID}/edit", f"/orders/{OID}/delete", f"/orders/{OID}/alteration"]
CUTTER_OK = ["/cutting"]

with TestClient(app, base_url="https://testserver") as c:
    print("\nlanding page per role")
    login(c, "", "ownerpass")
    r = c.get("/", follow_redirects=False)
    check("owner lands on the board", r.status_code == 200 and ONO in r.text)
    c.get("/logout")

    login(c, "Suresh")
    r = c.get("/", follow_redirects=False)
    check("cutting master redirected to /cutting", r.headers.get("location") == "/cutting")
    c.get("/logout")

    login(c, "Padma")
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
    r = c.get("/stitching", follow_redirects=False)
    check("worker blocked from Stitching", r.headers.get("location") == "/")
    print("\nsign-in links are the owner's alone")
    razia = str(query("select id from staff where name = 'Razia'"))
    links_before = query("select count(*) from staff_links")
    for who in ("Padma", "Suresh"):
        c.get("/logout"); login(c, who)
        for path, data in ((f"/staff/{razia}/link", {}), (f"/staff/{razia}/link/off", {}),
                           (f"/staff/{razia}/remove", {}), (f"/staff/{razia}", {"role": "owner"}),
                           ("/staff", {"name": "Intruder", "role": "worker"})):
            r = c.post(path, data=data, follow_redirects=False)
            check(f"{who} cannot post {path.replace(razia, '{id}')}",
                  r.status_code == 303 and r.headers.get("location") == "/", r.status_code)
    check("and nothing was made, changed or removed",
          query("select count(*) from staff_links") == links_before + 2  # their own two sign-ins
          and query("select role::text from staff where name = 'Razia' and active") == "worker"
          and query("select count(*) from staff where name = 'Intruder'") == 0)
    c.get("/logout"); login(c, "Padma")

    print("\nwhat a worker actually sees")
    r = c.get("/mine")
    check("worker sees their own work", r.status_code == 200 and "2 blouses" in r.text)
    check("no customer name on the worker screen",
          "Priya" not in r.text and "Mrs Rao" not in r.text and "Sunitha" not in r.text)
    check("no phone number", "98480" not in r.text and "9876543210" not in r.text)
    check("no money anywhere", "₹" not in r.text)
    c.get("/logout")

    print("\ncutting master")
    login(c, "Suresh")
    r = c.get("/cutting")
    check("can see the cutting queue", r.status_code == 200)
    check("sees first names only", "Priya" in r.text and "Reddy" not in r.text)
    check("no phone numbers", "9876543210" not in r.text)
    check("no money", "₹" not in r.text)
    for path in OWNER_ONLY:
        r = c.get(path, follow_redirects=False)
        check(f"cutter blocked from {path.split('?')[0]}",
              r.status_code == 303 and r.headers.get("location") == "/", r.status_code)
    for path in ("/cutting?v=assign", "/stitching"):
        r = c.get(path)
        check(f"{path} opens for him, first names only, no phone or money",
              r.status_code == 200 and "Reddy" not in r.text and "9876543210" not in r.text
              and "₹" not in r.text, r.status_code)
    r = c.get("/cutting?v=stitching", follow_redirects=False)
    check("his old Stitching place goes to the Stitching page",
          r.status_code == 303 and r.headers.get("location") == "/stitching")
    r = c.post(f"/orders/{OID}/alteration", data={"garments": "x", "promised_date": "2030-01-01"},
               follow_redirects=False)
    check("he can't record an alteration (it carries money)",
          r.status_code == 303 and r.headers.get("location") == "/")
    r = c.get("/cutting?q=priya")
    check("find works on the first name", r.status_code == 200 and "Priya" in r.text and "0 for" not in r.text)
    r = c.get("/cutting?q=Reddy")
    check("find never matches a surname he can't see", "0 for" in r.text and "Priya" not in r.text)
    r = c.get("/cutting?q=98765")
    check("find never matches a phone number", "0 for" in r.text)
    r = c.get("/cutting", params={"q": ONO})
    check("find by order number gives that order alone",
          "1 for" in r.text and f"/cutting/orders/{OID}" in r.text)
    r = c.get("/cutting", params={"q": ONO.split("-")[1]})
    check("the number without B- works too", "1 for" in r.text and f"/cutting/orders/{OID}" in r.text)
    fid = str(query("""insert into orders (order_no, customer_id, garments, promised_date, total_amount)
                       select next_order_no(), id, 'finished kurta', current_date, 900
                       from customers where name = 'Mrs Rao' returning id"""))
    query("update orders set status = 'done' where id = $1::uuid", fid)
    fno = query("select order_no from orders where id = $1::uuid", fid)
    r = c.get("/cutting", params={"q": fno})
    check("he can find a finished order by its number, still without money or phone",
          f"/cutting/orders/{fid}" in r.text and "finished" in r.text
          and "₹" not in r.text and "9848012345" not in r.text and "Rao" not in r.text)
    link = f"/cutting/orders/{OID}"
    check("the order is waiting to be cut", link in c.get("/cutting").text)
    r = c.post(f"/orders/{OID}/cut", follow_redirects=False)
    check("cutter can mark something cut", r.status_code == 303)
    next_place = "/stitching" if query("select assigned_to from orders where id = $1::uuid", OID) else "/cutting?v=assign"
    check("once cut, it leaves To cut for the next place",
          link not in c.get("/cutting").text and link in c.get(next_place).text)

    # a tailor is chosen only once it is cut
    UNCUT = str(query("select id from orders where status = 'not_done' and cut_at is null"
                      " order by order_no limit 1"))
    padma = str(query("select id from staff where name = 'Padma'"))
    before = query("select assigned_to from orders where id = $1::uuid", UNCUT)
    r = c.post(f"/orders/{UNCUT}/assign", data={"assigned_to": padma}, follow_redirects=False)
    check("a tailor can't be given an order that isn't cut",
          r.headers.get("location", "").endswith("?problem=cut_first#stitch")
          and query("select assigned_to from orders where id = $1::uuid", UNCUT) == before)
    r = c.get(f"/cutting/orders/{UNCUT}?problem=cut_first")
    check("his order page offers no tailor before the cut, and says why",
          'action="/orders/' + UNCUT + '/assign"' not in r.text and "Mark it cut first" in r.text)
    was = query("select assigned_to::text || '|' || coalesce(with_whom, '') from orders where id = $1::uuid", OID)
    r = c.post(f"/orders/{OID}/assign", data={"assigned_to": padma}, follow_redirects=False)
    check("once cut, he can give it to a tailor", str(query(
        "select assigned_to from orders where id = $1::uuid", OID)) == padma)
    check("and his order page offers the choice", 'action="/orders/' + OID + '/assign"'
          in c.get(f"/cutting/orders/{OID}").text)
    c.post(f"/orders/{OID}/assign", data={"assigned_to": ""})
    check("taking the tailor off is always allowed",
          query("select assigned_to from orders where id = $1::uuid", OID) is None)
    if was:  # put back who it was with: later checks count on it
        sid, ww = was.split("|", 1)
        query("update orders set assigned_to = $2::uuid, with_whom = nullif($3, '') where id = $1::uuid", OID, sid, ww)
    c.get("/logout")
    login(c, "Padma")
    r = c.get("/cutting?v=assign", follow_redirects=False)
    check("a worker can't open the cutting places", r.status_code == 303 and r.headers.get("location") == "/")
    c.get("/logout")

    print("\nworker moving status — only their own, never collected")
    c.get("/logout"); login(c, "Padma")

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
    print("\nthe tailors' queue: cut, nobody on it, one at a time")
    # Sunitha's lehenga has no tailor: once cut it waits in the queue. One more
    # cut order, and one not cut, to try taking a second and an uncut one.
    LEH = str(query("select id from orders where garments = 'lehenga'"))
    query("update orders set cut_at = now() where id = $1::uuid", LEH)
    LEH_NO = query("select order_no from orders where id = $1::uuid", LEH)
    SECOND = str(query("""insert into orders (order_no, customer_id, garments, promised_date, cut_at)
                          select next_order_no(), id, 'queue kurta', current_date + 9, now()
                          from customers where name = 'Sunitha Varma' returning id"""))
    UNCUT_Q = str(query("""insert into orders (order_no, customer_id, garments, promised_date)
                           select next_order_no(), id, 'uncut skirt', current_date + 9
                           from customers where name = 'Sunitha Varma' returning id"""))
    c.get("/logout"); login(c, "Razia")  # Razia is on THEIRS, not finished
    r = c.get("/mine")
    check("a tailor sees the queue", "Waiting for a tailor" in r.text and "lehenga" in r.text)
    check("the queue shows no customer, phone or money",
          "Sunitha" not in r.text and "Varma" not in r.text and "98480" not in r.text and "₹" not in r.text)
    check("a busy tailor is offered nothing to take",
          f'/orders/{LEH}/claim' not in r.text and "When it's finished you can take the next one" in r.text)
    r = c.post(f"/orders/{LEH}/claim", follow_redirects=False)
    check("and can't take one by sending the form anyway",
          r.headers.get("location") == "/mine?problem=busy"
          and query("select assigned_to from orders where id = $1::uuid", LEH) is None)
    r = c.post(f"/orders/{MINE}/release", follow_redirects=False)
    check("can't put someone else's order back in the queue",
          str(query("select s.name from orders o join staff s on s.id = o.assigned_to where o.id = $1::uuid", MINE)) == "Padma")
    c.get("/logout"); login(c, "Padma")  # Padma's only order is finished
    r = c.get("/mine", params={"q": LEH_NO})
    check("find in the queue by order number", f'/orders/{LEH}/claim' in r.text
          and f'/orders/{SECOND}/claim' not in r.text)
    r = c.get("/mine", params={"q": query("select order_no from orders where id = $1::uuid", UNCUT_Q)})
    check("an order that isn't cut says so, and can't be taken",
          "cut yet" in r.text and f'/orders/{UNCUT_Q}/claim' not in r.text)
    r = c.post(f"/orders/{UNCUT_Q}/claim", follow_redirects=False)
    check("taking an uncut order is refused", r.headers.get("location") == "/mine?problem=gone"
          and query("select assigned_to from orders where id = $1::uuid", UNCUT_Q) is None)
    r = c.post(f"/orders/{LEH}/claim", follow_redirects=False)
    check("a free tailor takes the order", r.headers.get("location") == f"/mine?took={LEH_NO}"
          and query("select s.name || '|' || o.with_whom from orders o join staff s on s.id = o.assigned_to"
                    " where o.id = $1::uuid", LEH) == "Padma|Padma")
    r = c.post(f"/orders/{SECOND}/claim", follow_redirects=False)
    check("one at a time: a second is refused", r.headers.get("location") == "/mine?problem=busy"
          and query("select assigned_to from orders where id = $1::uuid", SECOND) is None)
    r = c.post(f"/orders/{THEIRS}/claim", follow_redirects=False)
    check("an order someone else has can't be taken",
          str(query("select s.name from orders o join staff s on s.id = o.assigned_to where o.id = $1::uuid", THEIRS)) == "Razia")
    c.post(f"/orders/{LEH}/release")
    check("taken by mistake: put back in the queue",
          query("select assigned_to is null and with_whom is null from orders where id = $1::uuid", LEH))
    c.get("/logout"); login(c, "Suresh")
    r = c.post(f"/orders/{SECOND}/claim", follow_redirects=False)
    check("only a tailor can take from the queue",
          r.headers.get("location") == "/" and query("select assigned_to from orders where id = $1::uuid", SECOND) is None)
    r = c.get("/stitching")
    check("Stitching lists what is waiting, and every tailor", LEH_NO in r.text
          and "Padma" in r.text and "Razia" in r.text and f"/cutting/orders/{LEH}" in r.text)
    c.post(f"/orders/{SECOND}/assign", data={"assigned_to": str(query("select id from staff where name = 'Razia'"))})
    check("he can still give more to a busy tailor (the rule is for taking)",
          str(query("select s.name from orders o join staff s on s.id = o.assigned_to where o.id = $1::uuid", SECOND)) == "Razia")
    query("delete from orders where id = any($1::uuid[])", [SECOND, UNCUT_Q])
    query("update orders set cut_at = null where id = $1::uuid", LEH)  # later checks expect it uncut

    print("\nno taking work out of the shop: the cut pieces come back next morning")
    c.get("/logout"); login(c, "Suresh")
    r = c.post(f"/orders/{THEIRS}/offsite", data={"off": "1"}, follow_redirects=False)
    check("the old 'Taking it with me' address is gone", r.status_code in (404, 405), r.status_code)
    r = c.get("/cutting")
    check("his screen offers no such button and no Away place",
          "Taking it with me" not in r.text and "?v=away" not in r.text)
    c.get("/logout"); login(c, "", "ownerpass")
    r = c.get("/")
    check("the owner's board has no Away place either",
          "?v=away" not in r.text and "away from shop" not in r.text)

    print("\nbad credentials")
    r = c.post("/login", data={"password": "wrong"}, follow_redirects=False)
    check("wrong shop password rejected", r.status_code == 401)
    r = c.post("/join/not-a-real-link", follow_redirects=False)
    check("a made-up link rejected", r.status_code == 404 and "s" not in r.cookies)
    r = c.post("/login", data={"password": "ownerpass"}, follow_redirects=False)
    check("the shop password still works", r.status_code == 303)

print("\nediting is the owner's, and stays hers in History")
EDITME = str(query("""select o.id from orders o join staff s on s.id = o.assigned_to
                      where lower(s.name) = 'razia' limit 1"""))
with TestClient(app, base_url="https://testserver") as c:
    login(c, "Razia")
    r = c.post(f"/orders/{EDITME}/edit", data={"garments": "hacked", "promised_date": "2030-01-01"},
               follow_redirects=False)
    check("worker cannot post an edit", r.status_code == 303 and r.headers.get("location") == "/")
    c.get("/logout"); login(c, "Suresh")
    r = c.post(f"/orders/{EDITME}/edit", data={"garments": "hacked", "promised_date": "2030-01-01"},
               follow_redirects=False)
    check("cutter cannot post an edit", r.headers.get("location") == "/")
    check("and nothing changed", query("select garments from orders where id = $1::uuid", EDITME) != "hacked")
    no = query("select order_no from orders where id = $1::uuid", EDITME)
    r = c.post(f"/orders/{EDITME}/delete", data={"confirm_no": no}, follow_redirects=False)
    check("cutter cannot delete an order", r.headers.get("location") == "/")
    c.get("/logout"); login(c, "Razia")
    r = c.post(f"/orders/{EDITME}/delete", data={"confirm_no": no}, follow_redirects=False)
    check("worker cannot delete an order", r.headers.get("location") == "/")
    check("and it still exists", query("select count(*) from orders where id = $1::uuid", EDITME) == 1)
    c.get("/logout"); login(c, "Suresh")
    c.get("/logout"); login(c, "", "ownerpass")
    g = query("select garments from orders where id = $1::uuid", EDITME)
    d = str(query("select promised_date + 1 from orders where id = $1::uuid", EDITME))
    c.post(f"/orders/{EDITME}/edit", data={"customer_action": "keep", "garments": g, "promised_date": d,
           "fabric": "customer", "with_whom": "Razia", "advance_paid": "100", "total_amount": "300",
           "payment": "unpaid"})
    c.get("/logout"); login(c, "Razia")
    c.post(f"/orders/{EDITME}/status", data={"status": "done"})
    check("worker's tap is stamped with the worker", query(
        "select count(*) from status_log where order_id = $1::uuid and source <> 'edit' and by_staff is not null",
        EDITME) >= 1)
    check("owner's edit is never stamped as the worker's", query(
        "select count(*) from status_log where order_id = $1::uuid and source = 'edit' and by_staff is not null",
        EDITME) == 0 and query(
        "select count(*) from status_log where order_id = $1::uuid and source = 'edit'", EDITME) == 1)

print("\nthe cutting master's order page: everything but money")
SUN = str(query("""select o.id from orders o join customers c on c.id = o.customer_id
                   where c.name = 'Sunitha Varma'"""))
SUN_PAGE = f"/cutting/orders/{SUN}"
query("insert into received_items (order_id, kind) values ($1::uuid, 'blouse piece')", SUN)
query("update orders set trial_date = current_date + 2 where id = $1::uuid", SUN)
with TestClient(app, base_url="https://testserver") as c:
    login(c, "", "ownerpass")
    # an owner edit whose History line names money
    c.post(f"/orders/{SUN}/edit", data={
        "customer_action": "keep", "garments": "lehenga", "promised_date": str(query(
            "select promised_date from orders where id = $1::uuid", SUN)),
        "trial_date": str(query("select trial_date from orders where id = $1::uuid", SUN)),
        "fabric": "both", "with_whom": "", "advance_paid": "1300", "total_amount": "4,700",
        "payment": "part_paid"})
    c.post(f"/orders/{SUN}/notes", data={"body": "Mirror work on the border"})
    check("owner edit logged with money in it", "₹4,700" in str(query(
        "select note from status_log where order_id = $1::uuid and source = 'edit'", SUN)))
    c.get("/logout")

    login(c, "Suresh")
    r = c.get("/cutting")
    check("the cutting list opens each order", SUN_PAGE in r.text)
    r = c.get(SUN_PAGE)
    check("cutter opens the order", r.status_code == 200 and "lehenga" in r.text)
    check("sees the first name only", "Sunitha" in r.text and "Varma" not in r.text)
    check("sees trial date, fabric, their things", "Trial" in r.text and "Some theirs, some ours" in r.text
          and "blouse piece" in r.text)
    check("sees the owner's note", "Mirror work on the border" in r.text)
    check("no money at all", "₹" not in r.text and "4,700" not in r.text and "4700" not in r.text
          and "1,300" not in r.text)
    check("no phone number", "9848067890" not in r.text and "98480" not in r.text)
    check("not the owner's edit notes (they name money)", "Edited" not in r.text)
    check("no links into owner screens",
          f"/orders/{SUN}/edit" not in r.text and "/customers/" not in r.text and f'href="/orders/{SUN}"' not in r.text)

    r = c.post(f"/orders/{SUN}/notes", data={"body": "Cut on Tuesday, border needs care"}, follow_redirects=False)
    check("cutter adds a note, lands back on his page", r.headers.get("location") == f"{SUN_PAGE}?added=note#notes")
    check("signed with his name", query(
        "select by_name from order_notes where order_id = $1::uuid and body like 'Cut on Tuesday%'", SUN) == "Suresh")
    r = c.post(f"/orders/{SUN}/notes", data={"body": ""}, follow_redirects=False)
    check("an empty note is refused, back to his page", r.headers.get("location", "").startswith(f"{SUN_PAGE}?problem=empty"))
    r = c.post(f"/orders/{SUN}/status", data={"status": "done"}, follow_redirects=False)
    check("a status tap brings him back to the order", r.headers.get("location") == SUN_PAGE)
    r = c.post(f"/orders/{SUN}/cut", headers={"referer": f"https://testserver{SUN_PAGE}"}, follow_redirects=False)
    check("so does Mark cut", r.headers.get("location", "").endswith(SUN_PAGE))
    c.post(f"/orders/{SUN}/status", data={"status": "not_done"})
    r = c.get(SUN_PAGE)
    check("History has his status taps", "done" in r.text and "History" in r.text)
    c.get("/logout")

    login(c, "Padma")
    r = c.get(SUN_PAGE, follow_redirects=False)
    check("worker blocked from the order page", r.status_code == 303 and r.headers.get("location") == "/")
    before = query("select count(*) from order_notes")
    r = c.post(f"/orders/{SUN}/notes", data={"body": "worker was here"}, follow_redirects=False)
    check("worker cannot add a note", r.headers.get("location") == "/" and query("select count(*) from order_notes") == before)
    r = c.get("/mine")
    check("worker screen shows no notes", "Mirror work" not in r.text and "Cut on Tuesday" not in r.text)
    c.get("/logout")

    login(c, "", "ownerpass")
    r = c.get(f"/orders/{SUN}")
    check("owner sees the cutter's note on her page", "Cut on Tuesday, border needs care" in r.text and "Suresh" in r.text)
    r = c.get(SUN_PAGE)
    check("owner may open the cutting view too", r.status_code == 200)
    r = c.post(f"/orders/{SUN}/notes", data={"body": "Ask about blouse length"}, follow_redirects=False)
    check("owner's note returns to her own page", r.headers.get("location") == f"/orders/{SUN}?added=note#notes")
    r = c.get("/cutting/orders/00000000-0000-4000-8000-000000000000", follow_redirects=False)
    check("an order that doesn't exist is a 404", r.status_code == 404)

print("\nthe sign-in cookie stays Secure except phone testing on the home Wi-Fi")
from app import config  # noqa: E402


def cookie_flags(base, lan):
    config.LAN_TESTING = lan
    with TestClient(app, base_url=base) as cc:
        r = cc.post("/login", data={"password": "ownerpass"}, follow_redirects=False)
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
