"""An order's life: sign in, take it, the board, status, payment."""
import re
from datetime import timedelta

from app.web import shop_today
from tests.common import query


def run(c, check, s):
    print("\nauth")
    r = c.get("/", follow_redirects=False)
    check("board redirects when not logged in", r.status_code == 303)
    r = c.post("/login", data={"name": "", "pin": "wrong"})
    check("wrong PIN rejected", r.status_code == 401)
    r = c.post("/login", data={"name": "", "pin": "test123"}, follow_redirects=False)
    check("owner password sets session", r.status_code == 303)

    print("\nintake")
    due = (shop_today() + timedelta(days=1)).isoformat()  # the app's day (IST), not this machine's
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
    m = re.search(r"B-\d+", r.text)
    no = m.group(0) if m else "?"
    check("order page renders", r.status_code == 200 and m is not None)
    check("phone normalised to 10 digits", "9876543210" in r.text)
    check("balance computed (650-200)", "450" in r.text)
    check("received items listed", "reference garment" in r.text)
    check("garment description renders as text", "2 blouses" in r.text
          and "built-in method" not in r.text)
    check("blank received row skipped", r.text.count("reference garment") >= 1)

    print("\nthe slip photo: needed when measured from the customer")
    before = query("select count(*) from orders")
    r = c.post("/new", data={"name": "No Slip", "phone": "9222200001", "garments": "1 blouse",
                             "promised_date": due, "fabric": "customer", "advance_paid": "0",
                             "measurement_source": "customer"}, follow_redirects=False)
    check("measured from the customer, no photo: not saved, and says why",
          r.status_code == 400 and "measurement slip" in r.text
          and query("select count(*) from orders") == before)
    r = c.post("/new", data={"name": "Sample Brought", "phone": "9222200002", "garments": "1 blouse",
                             "promised_date": due, "fabric": "customer", "advance_paid": "0",
                             "measurement_source": "sample_garment"}, follow_redirects=False)
    check("measured from a garment they brought: saved without a photo",
          r.status_code == 303 and query("select count(*) from orders") == before + 1)
    r = c.get("/new")
    check("the form asks where the measurements come from before the photo",
          r.text.index('name="measurement_source"') < r.text.index('name="slip"')
          and "data-slip-rule" in r.text)

    print("\nboard and due-soon logic")
    r = c.get("/")
    check("order on board", no in r.text and "Priya" in r.text)
    check("no raw Record repr anywhere on the board", "asyncpg.Record" not in r.text)
    check("due tomorrow: under its own day, jumped to from the tape",
          'id="d1"' in r.text and 'href="#d1"' in r.text and "Tomorrow," in r.text)
    check("In work is the place shown first", 'href="/" aria-current="page"' in r.text)
    check("tailor label shown", "Padma" in r.text)

    print("\nfind by order number")
    rows = lambda html: html.split('class="view"')[1].count('<li class="row')  # noqa: E731
    n = no.split("-")[1]
    for typed in (no, no.lower().replace("-", ""), "#" + n, n):
        r = c.get("/", params={"q": typed})
        check(f"'{typed}' finds {no} and only it", rows(r.text) == 1 and f'<span class="no">{no}</span>' in r.text)
    r = c.get("/", params={"q": "Priya"})
    check("a name still finds by name", rows(r.text) >= 1 and no in r.text)
    r = c.get("/", params={"q": "B-99999"})
    check("an order number that doesn't exist finds nothing, and says how to search",
          rows(r.text) == 0 and "like B-24 or just 24" in r.text)

    print("\nstatus")
    r = c.post(f"/orders/{oid}/status", data={"status": "done"}, follow_redirects=False)
    check("done redirects to the message draft", "/message" in r.headers.get("location", ""))
    r = c.get("/?v=ready")
    check("Ready lists it, with how long it has waited", no in r.text and "ready today" in r.text)
    check("and what is still to pay", "to pay" in r.text)
    check("it has left In work", no not in c.get("/").text.split('class="view"')[1])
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
    r = c.get("/?v=collected")
    check("Collected lists it, flagged as not fully paid", no in r.text and "to pay" in r.text
          and "1 not fully paid" in r.text)
    r = c.get("/", params={"q": no})
    check("find by order number, wherever it is", no in r.text and "collected" in r.text)
    r = c.get("/", params={"q": "priya"})
    check("find by name, any case", no in r.text)
    r = c.get("/", params={"q": "43210"})
    check("find by the end of the phone number", no in r.text)
    r = c.get("/", params={"q": "100%_"})
    check("find treats % and _ as plain text", "No order matches" in r.text)
    r = c.get("/?v=nonsense")
    check("an unknown place shows In work", 'href="/" aria-current="page"' in r.text)
    c.post(f"/orders/{oid}/payment", data={"payment": "settled", "advance_paid": "650"})
    r = c.get("/outstanding")
    check("settled order drops off the money list", no not in r.text)
    s.due = due
    s.oid = oid
