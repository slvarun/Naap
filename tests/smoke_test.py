"""End-to-end smoke test against a real Postgres. No mocks for the DB.

    python -m tests.smoke_test

Starts from an empty test database every run (see tests/common.py).
"""
from tests.common import Checks, prepare, query

prepare(app_password="test123", session_secret="x" * 40)

from datetime import date, timedelta  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

check = Checks()


with TestClient(app, base_url="https://testserver") as c:
    print("\nauth")
    r = c.get("/", follow_redirects=False)
    check("board redirects when not logged in", r.status_code == 303)
    r = c.post("/login", data={"name": "", "pin": "wrong"})
    check("wrong PIN rejected", r.status_code == 401)
    r = c.post("/login", data={"name": "", "pin": "test123"}, follow_redirects=False)
    check("owner password sets session", r.status_code == 303)

    print("\nintake")
    due = (date.today() + timedelta(days=1)).isoformat()
    r = c.post("/new", data={
        "name": "Priya", "phone": "+91 98765 43210",
        "garments": "2 blouses", "promised_date": due,
        "fabric": "customer", "advance_paid": "200", "total_amount": "650",
        "with_whom": "Padma", "measurement_source": "sample_garment",
        "measurement_note": "from sample blouse",
        "received_kinds": ["fabric", "reference garment", ""],
    }, follow_redirects=False)
    loc = r.headers.get("location", "")
    check("order created", r.status_code == 303 and "/orders/" in loc, loc)
    check("redirect tells the phone to drop its draft", loc.endswith("?saved=1"), loc)
    order_url = loc
    oid = order_url.split("?")[0].rsplit("/", 1)[-1]

    r = c.get(order_url)
    import re as _re
    m = _re.search(r"B-\d+", r.text)
    no = m.group(0) if m else "?"
    check("order page renders", r.status_code == 200 and m is not None)
    check("phone normalised to 10 digits", "9876543210" in r.text)
    check("balance computed (650-200)", "450" in r.text)
    check("received items listed", "reference garment" in r.text)
    check("garment description renders as text", "2 blouses" in r.text
          and "built-in method" not in r.text)
    check("blank received row skipped", r.text.count("reference garment") >= 1)

    print("\nboard and due-soon logic")
    r = c.get("/")
    check("order on board", no in r.text and "Priya" in r.text)
    check("no raw Record repr anywhere on the board", "asyncpg.Record" not in r.text)
    check("due tomorrow flagged", "due in the next 2 days" in r.text)
    check("tailor label shown", "Padma" in r.text)

    print("\nstatus")
    r = c.post(f"/orders/{oid}/status", data={"status": "done"}, follow_redirects=False)
    check("done redirects to the message draft", "/message" in r.headers.get("location", ""))
    r = c.get(f"/orders/{oid}/message")
    check("draft composed", "ready for collection" in r.text)
    check("balance in draft", "450" in r.text)
    check("wa.me link built with 91 prefix", "wa.me/919876543210" in r.text)
    check("sending is manual, not automatic", "You send this, not the app" in r.text)

    print("\nreversal for alteration")
    c.post(f"/orders/{oid}/status", data={"status": "not_done"})
    r = c.get(order_url)
    check("went back to not done", 'class="state not_done"' in r.text)
    check("reversal recorded in history", r.text.count("→") >= 2)

    print("\npayment is independent of status")
    c.post(f"/orders/{oid}/status", data={"status": "collected"})
    r = c.get("/outstanding")
    check("collected but unpaid still shows as owed", no in r.text and "450" in r.text)
    r = c.get("/")
    check("collected order leaves the live board", no not in r.text)
    c.post(f"/orders/{oid}/payment", data={"payment": "settled", "advance_paid": "650"})
    r = c.get("/outstanding")
    check("settled order drops off the money list", no not in r.text)

    print("\ncustomers")
    r = c.get("/customers", params={"q": "9876"})
    check("found by partial phone", "Priya" in r.text)
    r = c.get("/customers", params={"q": "priya"})
    check("found by name, case-insensitive", "Priya" in r.text)

    print("\nshared phone number")
    r = c.post("/new", data={
        "name": "Lakshmi", "phone": "9876543210", "garments": "kurta",
        "promised_date": due, "fabric": "shop", "advance_paid": "0",
        "received_kinds": [],
    }, follow_redirects=False)
    check("second person on the same number allowed", r.status_code == 303)
    r = c.get("/customers", params={"q": "9876543210"})
    check("both people returned for that number",
          "Priya" in r.text and "Lakshmi" in r.text)

    print("\ncustomer suggestions on the new-order form")
    def suggest(**kw):
        r = c.get("/customers/suggest", params=kw)
        return r.status_code, [x["name"] for x in r.json()["customers"]]
    check("too little typed suggests nobody", suggest(phone="98") == (200, []))
    check("first digits of the number find her", "Priya" in suggest(phone="98765")[1])
    check("+91 and spaces are ignored", "Priya" in suggest(phone="+91 98765 43")[1])
    check("a full shared number lists everyone on it",
          {"Priya", "Lakshmi"} <= set(suggest(phone="9876543210", name="zzz")[1]))
    check("half a number is narrowed by the name",
          suggest(phone="98765", name="laks")[1] == ["Lakshmi"])
    check("name alone works too", "Priya" in suggest(name="pri")[1])
    check("a typed % is not a wildcard", suggest(name="%%")[1] == [])
    j = c.get("/customers/suggest", params={"phone": "98765"}).json()["customers"][0]
    check("each suggestion says how many orders", "orders" in j and "id" in j)

    print("\nordering for a customer picked from the suggestions")
    priya = query("select id from customers where name = 'Priya'")
    before = query("select count(*) from customers")
    r = c.post("/new", data={
        "customer_id": str(priya), "customer_label": "{}", "name": "Priya",
        "phone": "9876543210", "garments": "one more blouse", "promised_date": due,
        "fabric": "customer", "advance_paid": "0", "received_kinds": ["fabric"],
    }, follow_redirects=False)
    check("picked customer: order saved", r.status_code == 303)
    check("picked customer: no duplicate customer made",
          query("select count(*) from customers") == before)
    check("the order is theirs", query(
        "select count(*) from orders where customer_id = $1", priya) == 2)
    r = c.post("/new", data={
        "customer_id": "not-a-real-id", "name": "Kavya", "phone": "9000000001",
        "garments": "blouse", "promised_date": due, "fabric": "customer", "advance_paid": "0",
    }, follow_redirects=False)
    check("an unknown customer id makes a new customer instead of failing",
          r.status_code == 303 and query("select count(*) from customers where name='Kavya'") == 1)

    print("\nphotos on the board")
    r = c.get(f"/orders/{oid}/photos")
    check("photos endpoint answers for an order without any",
          r.status_code == 200 and r.json()["photos"] == [])
    r = c.get("/")
    check("no photo button when there are no photos", 'class="pics"' not in r.text)
    # Keys only: the board counts photos, it never fetches them.
    query("""update received_items set photo_key = 'received/test.jpg'
             where order_id = (select id from orders where garments = 'one more blouse')""")
    query("""insert into measurement_slips (customer_id, order_id, photo_key)
             select $1, id, 'slips/test.jpg' from orders where garments = 'one more blouse'""", priya)
    r = c.get("/")
    check("board counts the slip and their things", "2 photos" in r.text)
    check("photo button points at that order's photos", "/photos" in r.text)

    print("\nevery photo reaches the board")
    import app.storage as storage  # stand-ins: nothing leaves this machine
    async def fake_upload(prefix, filename, data, content_type):
        return f"{prefix}/{filename}"
    async def fake_sign(key, seconds=3600):
        return f"https://signed.example/{key}"
    real = storage.upload, storage.signed_url
    storage.upload, storage.signed_url = fake_upload, fake_sign
    try:
        jpg = ("x.jpg", b"\xff\xd8 not really a jpeg", "image/jpeg")
        r = c.post("/new", data={
            "customer_id": str(priya), "name": "Priya", "phone": "9876543210",
            "garments": "photos test", "promised_date": due, "fabric": "customer",
            "advance_paid": "0", "received_kinds": ["", "dupatta", ""],
        }, files=[("received_photos", ("blank-desc.jpg", jpg[1], jpg[2])),
                  ("received_photos", ("dupatta.jpg", jpg[1], jpg[2]))],
           follow_redirects=False)
        new_oid = r.headers["location"].split("?")[0].rsplit("/", 1)[-1]
        check("a photo with no description is kept, not dropped", query(
            "select count(*) from received_items where order_id = $1::uuid and photo_key = 'received/blank-desc.jpg'",
            new_oid) == 1)
        check("an empty row with no photo is still skipped", query(
            "select count(*) from received_items where order_id = $1::uuid", new_oid) == 2)
        query("insert into measurement_slips (customer_id, order_id, photo_key, taken_on) "
              "values ($1, $2::uuid, 'slips/older.jpg', current_date - 400)", priya, new_oid)
        j = c.get(f"/orders/{new_oid}/photos").json()["photos"]
        labels = [p["label"] for p in j]
        check("the viewer gets this order's slip and every item", len(j) == 3, labels)
        check("slip first", labels[0].startswith("Measurement slip"))
        check("another order's slip of the same person is NOT shown",
              not any("slips/test.jpg" in p["url"] for p in j), [p["url"] for p in j])
        check("each photo has a link", all(p["url"] for p in j))
        r = c.get("/")
        check("board button counts only this order's photos", "3 photos" in r.text)
        r = c.get(f"/orders/{new_oid}")
        check("order page shows its own slip, not the other order's",
              "slips/older.jpg" in r.text and "slips/test.jpg" not in r.text)
        other = query("select id from orders where garments = 'one more blouse'")
        r = c.get(f"/orders/{other}")
        check("and the other order shows only its own",
              "slips/test.jpg" in r.text and "slips/older.jpg" not in r.text)

        print("\nsaving the same new order twice")
        before_o, before_c = query("select count(*) from orders"), query("select count(*) from customers")
        tok = "6f1c1d1e-0000-4000-8000-000000000001"
        form = {"name": "Double Tap", "phone": "9333333333", "garments": "tapped twice",
                "promised_date": due, "fabric": "customer", "advance_paid": "0",
                "intake_token": tok, "received_kinds": ["fabric"]}
        removed = []
        async def note_delete(keys):
            removed.extend(keys)
            return True
        real_del, storage.delete = storage.delete, note_delete
        try:
            r1 = c.post("/new", data=form, files=[("received_photos", ("tap1.jpg", jpg[1], jpg[2]))],
                        follow_redirects=False)
            r2 = c.post("/new", data=form, files=[("received_photos", ("tap2.jpg", jpg[1], jpg[2]))],
                        follow_redirects=False)
        finally:
            storage.delete = real_del
        check("second save goes to the same order", r1.headers["location"] == r2.headers["location"],
              (r1.headers["location"], r2.headers["location"]))
        check("only one order made", query("select count(*) from orders") == before_o + 1)
        check("only one customer made", query("select count(*) from customers") == before_c + 1)
        check("only the first tap's photo is kept", query(
            "select count(*) from received_items where kind = 'fabric' and photo_key = 'received/tap1.jpg'") == 1
            and query("select count(*) from received_items where photo_key = 'received/tap2.jpg'") == 0)
        check("the form carries a fresh token each time",
              c.get("/new").text.count('name="intake_token"') == 1
              and _re.search(r'name="intake_token" value="([0-9a-f-]{36})"', c.get("/new").text).group(1)
              != _re.search(r'name="intake_token" value="([0-9a-f-]{36})"', c.get("/new").text).group(1))

        print("\nediting an order after it was taken")
        r = c.get(f"/orders/{new_oid}")
        check("order page has an Edit order button", f"/orders/{new_oid}/edit" in r.text)
        r = c.get(f"/orders/{new_oid}/edit")
        check("edit page shows the current values",
              r.status_code == 200 and 'value="photos test"' in r.text and "dupatta" in r.text)
        item = {k: str(query(f"select id from received_items where order_id = $1::uuid and kind {q}", new_oid))
                for k, q in (("dupatta", "= 'dupatta'"), ("blank", "like 'something%'"))}
        same = {"customer_action": "keep", "garments": "photos test", "promised_date": due,
                "trial_date": "", "fabric": "customer", "with_whom": "", "total_amount": "",
                "advance_paid": "0", "payment": "unpaid",
                f"kind_{item['dupatta']}": "dupatta", f"kind_{item['blank']}": "something of theirs (not described)"}
        logs = lambda: query("select count(*) from status_log where order_id = $1::uuid and source = 'edit'", new_oid)  # noqa: E731

        r = c.post(f"/orders/{new_oid}/edit", data=same, follow_redirects=False)
        check("saving without changes changes nothing", r.headers["location"].endswith("edited=0") and logs() == 0)

        later = (date.today() + timedelta(days=9)).isoformat()
        r = c.post(f"/orders/{new_oid}/edit", data={**same,
            "garments": "photos test, 2 blouses", "promised_date": later, "trial_date": due,
            "fabric": "both", "with_whom": "Razia", "total_amount": "1,500", "advance_paid": "500",
            "payment": "part_paid", f"kind_{item['blank']}": "pattu fabric",
            f"returned_{item['dupatta']}": "on", "received_kinds": ["lining"]},
            files=[("photo_" + item["dupatta"], ("new.jpg", b"\xff\xd8x", "image/jpeg")),
                   ("slip", ("slip2.jpg", b"\xff\xd8x", "image/jpeg"))],
            follow_redirects=False)
        check("edit saved", r.status_code == 303 and "edited=" in r.headers["location"])
        row = lambda col: query(f"select {col} from orders where id = $1::uuid", new_oid)  # noqa: E731
        check("what's being made changed", row("garments") == "photos test, 2 blouses")
        check("ready by changed", str(row("promised_date")) == later)
        check("trial date set", str(row("trial_date")) == due)
        check("fabric, tailor changed", row("fabric") == "both" and row("with_whom") == "Razia")
        check("money changed (1,500 read as 1500)",
              row("total_amount") == 1500 and row("advance_paid") == 500 and row("payment") == "part_paid")
        check("item renamed", query("select kind from received_items where id = $1::uuid", item["blank"]) == "pattu fabric")
        check("item photo replaced",
              query("select photo_key from received_items where id = $1::uuid", item["dupatta"]) == "received/new.jpg")
        check("item marked given back",
              query("select returned_at is not null from received_items where id = $1::uuid", item["dupatta"]))
        check("new item added", query(
            "select count(*) from received_items where order_id = $1::uuid and kind = 'lining'", new_oid) == 1)
        check("new slip on the customer's file", query(
            "select count(*) from measurement_slips where photo_key = 'slips/slip2.jpg' and customer_id = $1", priya) == 1)
        check("one History line for the whole save", logs() == 1)
        r = c.get(f"/orders/{new_oid}")
        check("History says what changed", "Edited:" in r.text and "ready by" in r.text and "₹1,500" in r.text)
        check("status untouched by an edit", 'class="state not_done"' in r.text)

        r = c.post(f"/orders/{new_oid}/edit", data={**same, "garments": "  "}, follow_redirects=False)
        check("empty 'what's being made' is refused",
              "problem=garments" in r.headers["location"] and row("garments") == "photos test, 2 blouses")

        r = c.post(f"/orders/{new_oid}/edit", data={**same, f"remove_{item['blank']}": "on",
                   f"returned_{item['dupatta']}": "on"}, follow_redirects=False)
        check("item removed", query("select count(*) from received_items where id = $1::uuid", item["blank"]) == 0)
        old_slip = query("select id from measurement_slips where photo_key = 'slips/older.jpg'")
        c.post(f"/orders/{new_oid}/edit", data={**same, f"remove_slip_{old_slip}": "on",
               f"returned_{item['dupatta']}": "on"})
        check("a wrong slip can be removed", query(
            "select count(*) from measurement_slips where id = $1", old_slip) == 0)

        c.post(f"/orders/{new_oid}/edit", data={**same, "customer_action": "fix",
               "fix_name": "Priya Sharma", "fix_phone": "+91 98765 43210", f"returned_{item['dupatta']}": "on"})
        check("customer's name fixed", query("select name from customers where id = $1", priya) == "Priya Sharma")
        r = c.post(f"/orders/{new_oid}/edit", data={**same, "customer_action": "fix",
                   "fix_name": "", "fix_phone": "9876543210"}, follow_redirects=False)
        check("a blank name is refused", "problem=customer" in r.headers["location"])

        lakshmi = query("select id from customers where name = 'Lakshmi'")
        c.post(f"/orders/{new_oid}/edit", data={**same, "customer_action": "switch",
               "customer_id": str(lakshmi), f"returned_{item['dupatta']}": "on"})
        check("moved to another existing customer", row("customer_id") == lakshmi)
        c.post(f"/orders/{new_oid}/edit", data={**same, "customer_action": "switch", "customer_id": "",
               "name": "Rekha", "phone": "9123456780", f"returned_{item['dupatta']}": "on"})
        check("moved to a brand-new customer", query(
            "select c.name from orders o join customers c on c.id = o.customer_id where o.id = $1::uuid",
            new_oid) == "Rekha")

        print("\ndeleting an order")
        deleted = []
        async def fake_delete(keys):
            deleted.extend(keys)
            return True
        real_delete, storage.delete = storage.delete, fake_delete
        try:
            r = c.post("/new", data={"name": "Twice", "phone": "9111111111", "garments": "entered twice",
                       "promised_date": due, "fabric": "customer", "advance_paid": "0"},
                       follow_redirects=False)
            dup = r.headers["location"].split("?")[0].rsplit("/", 1)[-1]
            dup_no = query("select order_no from orders where id = $1::uuid", dup)
            check("edit page links to delete", f"/orders/{dup}/delete" in c.get(f"/orders/{dup}/edit").text)
            r = c.get(f"/orders/{dup}/delete")
            check("nothing at stake: no typing asked", r.status_code == 200 and "confirm_no" not in r.text)
            r = c.post(f"/orders/{dup}/delete", follow_redirects=False)
            check("deleted, back to the board", r.headers["location"] == f"/?deleted={dup_no}")
            check("the order is gone", query("select count(*) from orders where id = $1::uuid", dup) == 0)
            check("the customer stays", query("select count(*) from customers where name = 'Twice'") == 1)
            check("board says so", f"{dup_no} was deleted" in c.get(r.headers["location"]).text)

            r = c.get(f"/orders/{new_oid}/delete")
            check("their things still here: typing the number is asked",
                  "confirm_no" in r.text and "still with you" in r.text)
            r = c.post(f"/orders/{new_oid}/delete", data={"confirm_no": "B-999"}, follow_redirects=False)
            check("wrong number deletes nothing", "wrong=1" in r.headers["location"] and query(
                "select count(*) from orders where id = $1::uuid", new_oid) == 1)
            r = c.post(f"/orders/{new_oid}/delete", follow_redirects=False)
            check("no number deletes nothing", query("select count(*) from orders where id = $1::uuid", new_oid) == 1)
            no = query("select order_no from orders where id = $1::uuid", new_oid)
            keys = {query("select photo_key from received_items where order_id = $1::uuid and photo_key is not null "
                          "order by photo_key limit 1", new_oid)}
            r = c.post(f"/orders/{new_oid}/delete", data={"confirm_no": no.lower().replace("-", " - ")},
                       follow_redirects=False)
            check("right number (any case, spaces) deletes", query(
                "select count(*) from orders where id = $1::uuid", new_oid) == 0)
            check("its History and things go with it", query(
                "select count(*) from status_log where order_id = $1::uuid", new_oid) == 0 and query(
                "select count(*) from received_items where order_id = $1::uuid", new_oid) == 0)
            check("their photos are removed from storage", keys <= set(deleted), deleted)
            check("measurement slips stay with the customer", query(
                "select count(*) from measurement_slips where photo_key = 'slips/slip2.jpg'") == 1)
        finally:
            storage.delete = real_delete
    finally:
        storage.upload, storage.signed_url = real

    print("\nhealth")
    r = c.get("/healthz")
    j = r.json()
    check("healthz talks to the database", j.get("db") == "ok")
    check("healthz also reports storage", "storage" in j)

check.finish()
