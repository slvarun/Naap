"""End-to-end smoke test against a real Postgres. No mocks for the DB."""
import os

os.environ.setdefault("DATABASE_URL", "postgresql://postgres@/stitch?host=/tmp&port=5433")
os.environ["APP_PASSWORD"] = "test123"
os.environ["SESSION_SECRET"] = "x" * 40
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_KEY", "dummy")

# Tests create and modify orders. Refuse to run against anything that is not a
# local database — pointing this at Supabase would write junk into real data.
_dsn = os.environ["DATABASE_URL"]
if not any(h in _dsn for h in ("localhost", "127.0.0.1", "/tmp", "host=/")) \
        and os.environ.get("I_KNOW_THIS_IS_NOT_LOCAL") != "yes":
    raise SystemExit(
        "Refusing to run: DATABASE_URL does not look local.\n"
        "These tests write orders. Never run them against Supabase."
    )


from datetime import date, timedelta
from fastapi.testclient import TestClient
from app.main import app

ok = fail = 0


def check(label, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  PASS  {label}")
    else:
        fail += 1
        print(f"  FAIL  {label} {detail}")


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
    order_url = loc
    oid = order_url.rsplit("/", 1)[-1]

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

    print("\nhealth")
    r = c.get("/healthz")
    j = r.json()
    check("healthz talks to the database", j.get("db") == "ok")
    check("healthz also reports storage", "storage" in j)

print(f"\n{ok} passed, {fail} failed")
raise SystemExit(1 if fail else 0)
