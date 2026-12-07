"""Permission boundaries. The question is not what the menu shows —
it is what happens when someone types the URL directly."""
import os
os.environ.setdefault("DATABASE_URL", "postgresql://postgres@/stitch?host=/tmp&port=5433")
os.environ["APP_PASSWORD"] = "ownerpass"
os.environ["SESSION_SECRET"] = "abcdefghijklmnopqrstuvwxyz0123456789"
os.environ.setdefault("SUPABASE_URL", "https://x.supabase.co")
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


from fastapi.testclient import TestClient
from app.main import app
import asyncio, asyncpg

ok = fail = 0
def check(label, cond, detail=""):
    global ok, fail
    if cond: ok += 1; print(f"  PASS  {label}")
    else: fail += 1; print(f"  FAIL  {label} {detail}")

async def get_ids():
    c = await asyncpg.connect(os.environ["DATABASE_URL"])
    o = await c.fetchrow("select id, order_no from orders where status='not_done' limit 1")
    await c.close()
    return str(o["id"]), o["order_no"]
OID, ONO = asyncio.run(get_ids())

def login(c, name, pin):
    return c.post("/login", data={"name": name, "pin": pin}, follow_redirects=False)

OWNER_ONLY = ["/customers?q=a", "/outstanding", "/new", "/staff", f"/orders/{OID}",
              f"/orders/{OID}/message"]
CUTTER_OK  = ["/cutting"]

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
    check("worker sees their own work", r.status_code == 200)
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
    import asyncio as _a, asyncpg as _pg
    async def _ids():
        cc = await _pg.connect(os.environ["DATABASE_URL"])
        mine = await cc.fetchval("""select o.id from orders o join staff s on s.id=o.assigned_to
                                     where lower(s.name)='padma' and o.status='not_done' limit 1""")
        theirs = await cc.fetchval("""select o.id from orders o join staff s on s.id=o.assigned_to
                                       where lower(s.name)='razia' and o.status='not_done' limit 1""")
        await cc.close(); return str(mine), str(theirs)
    MINE, THEIRS = _a.run(_ids())

    r = c.post(f"/orders/{MINE}/status", data={"status": "done"}, follow_redirects=False)
    check("worker can finish their own order", r.headers.get("location") == "/mine")
    r = c.get("/mine")
    check("it shows as done on their screen", "Not finished after all" in r.text)

    r = c.post(f"/orders/{THEIRS}/status", data={"status": "done"}, follow_redirects=False)
    check("worker cannot touch someone else's order", r.headers.get("location") == "/mine")
    import asyncio as _a2
    async def _chk():
        cc = await _pg.connect(os.environ["DATABASE_URL"])
        v = await cc.fetchval("select status::text from orders where id=$1", THEIRS)
        await cc.close(); return v
    check("and it really did not change", _a2.run(_chk()) == "not_done")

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

print(f"\n{ok} passed, {fail} failed")
raise SystemExit(1 if fail else 0)
