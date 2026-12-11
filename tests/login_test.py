"""Signing in, and staying signed in only while that is still right.

    python -m tests.login_test

The rules:
  - "The owner" signs in with the shop password (APP_PASSWORD) and nothing else.
  - A person's name signs in with that person's PIN and nothing else. The
    shop password never stands in for someone else's PIN.
  - A session ends on the person's next tap when they are removed, their PIN
    is changed, or (for the shop password) APP_PASSWORD changes. Their role
    is read from the database on every request, never trusted from the cookie.
  - 5 wrong tries on one name lock that name for 15 minutes.
  - PINs are 4 to 6 digits.
"""
from tests.common import Checks, prepare, query

STAFF = [("Amma", "owner", "1111"), ("Suresh", "cutting_master", "2222"),
         ("Padma", "worker", "3333"), ("Razia", "worker", "4444")]
SHOP_PASSWORD = "shoppass9"


async def shop(conn):
    from app.auth import hash_pin
    for name, role, pin in STAFF:
        await conn.execute("insert into staff (name, role, pin_hash) values ($1, $2::staff_role, $3)",
                           name, role, hash_pin(pin))


prepare(app_password=SHOP_PASSWORD, session_secret="login-test-secret-0123456789abcdef",
        fixture=shop)

from concurrent.futures import ThreadPoolExecutor  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402
from app import config  # noqa: E402
from app.auth import signer  # noqa: E402
from app.main import app  # noqa: E402
from app.routes import login as login_route  # noqa: E402

check = Checks()
HOST = "testserver.local"  # where the test client keeps its cookies


def sign_in(c, name, pin):
    return c.post("/login", data={"name": name, "pin": pin}, follow_redirects=False)


def lands(c):
    """Where this phone ends up on opening the app: the role it really has."""
    r = c.get("/", follow_redirects=False)
    return r.headers.get("location", "/board") if r.status_code == 303 else "/board"


def be(c, cookie):
    """Switch the one client to another person's phone (their cookie, or none).
    One client throughout: each TestClient runs the app's startup, which
    would replace the database pool under the other."""
    c.cookies.clear()
    if cookie:
        c.cookies.set("s", cookie, domain=HOST)


def phone(c, name, pin):
    """Sign in on a fresh phone; that phone's cookie, or None if refused."""
    be(c, None)
    sign_in(c, name, pin)
    return c.cookies.get("s")


def fresh():
    login_route._wrong.clear()


def staff_id(name):
    return str(query("select id from staff where name = $1", name))


with TestClient(app, base_url="https://testserver") as c:
    print("\nthe shop password belongs to 'The owner' only")
    r = sign_in(c, "Padma", SHOP_PASSWORD)
    check("Padma + shop password: refused (the reported bug)", r.status_code == 401 and "s" not in r.cookies)
    check("and the page says it isn't Padma's PIN", "That isn't Padma's PIN" in r.text)
    check("nothing signed in", lands(c) == "/login")
    for name in ("Suresh", "Razia", "Amma"):
        check(f"{name} + shop password: refused", sign_in(c, name, SHOP_PASSWORD).status_code == 401)
    r = sign_in(c, "", SHOP_PASSWORD)
    check("The owner + shop password: signed in", r.status_code == 303)
    check("as the owner", lands(c) == "/board")
    fresh()

    print("\na PIN belongs to its own person only")
    be(c, None)
    check("Padma + Amma's PIN: refused", sign_in(c, "Padma", "1111").status_code == 401)
    check("Padma + Suresh's PIN: refused", sign_in(c, "Padma", "2222").status_code == 401)
    r = sign_in(c, "", "1111")
    check("The owner + Amma's PIN: refused (that option takes the shop password)", r.status_code == 401)
    check("and says to choose a name to use a PIN", "Choose your name first" in r.text)
    for name, role, pin in STAFF:
        fresh()
        phone(c, name, pin)
        where = lands(c)
        want = {"owner": "/board", "cutting_master": "/cutting", "worker": "/mine"}[role]
        check(f"{name} + own PIN: signed in as {role}", where == want, where)
    be(c, None)
    r = sign_in(c, "  padma ", " 3333 ")
    check("name in any case, stray spaces ignored", r.status_code == 303 and lands(c) == "/mine")
    be(c, None)
    fresh()
    check("empty PIN refused", sign_in(c, "Padma", "").status_code in (401, 422))
    check("unknown name refused", sign_in(c, "Nobody", "3333").status_code == 401)
    query("insert into staff (name, role, pin_hash) values ('NoPin', 'worker', 'x')")
    check("a raw stored value is not a PIN", sign_in(c, "NoPin", "x").status_code == 401)
    fresh()

    print("\nlogging out")
    phone(c, "Padma", "3333")
    c.get("/logout")
    check("after logout the app asks to sign in", lands(c) == "/login")

    print("\nthe cookie cannot be forged or carry a role")
    raw = phone(c, "Padma", "3333")
    check("the cookie does not hold a role", "role" not in signer.loads(raw))
    be(c, raw[:-2] + ("AA" if not raw.endswith("AA") else "BB"))
    check("a tampered cookie is refused", lands(c) == "/login")
    be(c, signer.dumps({"id": staff_id("Padma"), "name": "Padma", "role": "owner"}))
    check("a signed cookie claiming 'owner' without the PIN stamp is refused", lands(c) == "/login")
    be(c, signer.dumps({"id": staff_id("Padma"), "v": "0" * 16, "m": False}))
    check("a wrong PIN stamp is refused", lands(c) == "/login")
    be(c, signer.dumps({"id": staff_id("Padma"), "v": "0" * 16, "m": True}))
    check("a 'shop password' cookie with a wrong stamp is refused", lands(c) == "/login")
    be(c, signer.dumps("owner"))
    check("a signed non-session value is refused (it used to fall back to owner)", lands(c) == "/login")

    print("\nsessions end when the facts change")
    fresh()
    padma, owner = phone(c, "Padma", "3333"), phone(c, "", SHOP_PASSWORD)
    be(c, padma)
    check("Padma is signed in", lands(c) == "/mine")

    pid = staff_id("Padma")
    be(c, owner)
    c.post("/staff", data={"staff_id": pid, "role": "worker", "pin": "5555"})
    be(c, padma)
    check("owner changes Padma's PIN: her old session ends at once", lands(c) == "/login")
    check("her old PIN no longer works", sign_in(c, "Padma", "3333").status_code == 401)
    padma = phone(c, "Padma", "5555")
    check("her new PIN does", padma is not None and lands(c) == "/mine")

    be(c, owner)
    c.post("/staff", data={"staff_id": pid, "role": "cutting_master", "pin": ""})
    be(c, padma)
    check("owner makes Padma cutting master: her next tap has the new role", lands(c) == "/cutting")
    be(c, owner)
    c.post("/staff", data={"staff_id": pid, "role": "worker", "pin": ""})
    be(c, padma)
    check("and back to worker: the cutting queue is closed again",
          c.get("/cutting", follow_redirects=False).headers.get("location") == "/")

    suresh = phone(c, "Suresh", "2222")
    be(c, owner)
    c.post(f"/staff/{staff_id('Suresh')}/remove")
    be(c, suresh)
    check("owner removes Suresh: his session ends at once", lands(c) == "/login")
    check("and he cannot sign in again", sign_in(c, "Suresh", "2222").status_code == 401)

    aid = staff_id("Amma")
    amma = phone(c, "Amma", "1111")
    be(c, owner)
    c.post("/staff", data={"staff_id": aid, "role": "worker", "pin": ""})
    be(c, amma)
    check("an owner made a worker loses the owner screens at once",
          c.get("/outstanding", follow_redirects=False).headers.get("location") == "/")
    be(c, owner)
    c.post("/staff", data={"staff_id": aid, "role": "owner", "pin": ""})

    real = config.APP_PASSWORD
    try:
        config.APP_PASSWORD = "a-new-shop-password"
        be(c, owner)
        check("shop password changed: sessions made with the old one end", lands(c) == "/login")
        check("the old shop password no longer works", sign_in(c, "", real).status_code == 401)
        check("the new one does", sign_in(c, "", "a-new-shop-password").status_code == 303)
    finally:
        config.APP_PASSWORD = real

    print("\nguessing is stopped")
    fresh()
    be(c, None)
    for i in range(4):
        sign_in(c, "Razia", f"000{i}")
    r = sign_in(c, "Razia", "0009")
    check("5th wrong PIN locks the name", "Too many wrong tries" in r.text, r.text[:0])
    r = sign_in(c, "Razia", "4444")
    check("locked: even the right PIN is refused", r.status_code == 429 and "s" not in r.cookies)
    check("others can still sign in", phone(c, "Amma", "1111") is not None)
    be(c, None)
    for i in range(5):
        sign_in(c, "", f"guess{i}")
    check("the shop password locks the same way", sign_in(c, "", SHOP_PASSWORD).status_code == 429)
    for k in list(login_route._wrong):  # 15 minutes pass
        login_route._wrong[k] = [t - login_route.WINDOW - 1 for t in login_route._wrong[k]]
    check("after 15 minutes the right PIN works again", sign_in(c, "Razia", "4444").status_code == 303)
    be(c, None)
    sign_in(c, "Razia", "0001")
    sign_in(c, "Razia", "4444")
    check("a successful sign-in clears the count", not login_route._wrong.get("staff:razia"))
    be(c, None)
    for i in range(5):
        sign_in(c, "Razia", f"999{i}")
    check("Razia locked again", sign_in(c, "Razia", "4444").status_code == 429)
    phone(c, "", SHOP_PASSWORD)
    c.post("/staff", data={"staff_id": staff_id("Razia"), "role": "worker", "pin": "4545"})
    be(c, None)
    check("the owner setting her a new PIN lifts the lock, as the page says",
          sign_in(c, "Razia", "4545").status_code == 303)
    be(c, None)
    before = len(login_route._wrong)
    for i in range(50):
        sign_in(c, f"Made Up {i}", "1234")
    check("made-up names are not remembered (nothing for a stranger to fill)",
          len(login_route._wrong) == before)
    fresh()
    # 20 guesses sent at the same moment: each is counted before the next is
    # checked, so no more than 5 are ever tried against the PIN.
    be(c, None)
    with ThreadPoolExecutor(max_workers=20) as pool:
        codes = list(pool.map(lambda i: sign_in(c, "Padma", f"{1000 + i}").status_code, range(20)))
    check("guesses sent all at once still stop after 5",
          codes.count(401) <= login_route.TRIES and codes.count(429) >= 20 - login_route.TRIES, codes)
    fresh()

    print("\nPINs are 4 to 6 digits")
    phone(c, "", SHOP_PASSWORD)
    rid = staff_id("Razia")
    before = query("select pin_hash from staff where id = $1::uuid", rid)
    for bad in ("12", "abcd", "12a4", "1234567"):
        r = c.post("/staff", data={"staff_id": rid, "role": "worker", "pin": bad}, follow_redirects=False)
        check(f"'{bad}' refused", "problem=pin" in r.headers.get("location", ""))
    check("and Razia's PIN is unchanged", query("select pin_hash from staff where id = $1::uuid", rid) == before)
    check("the People page says why", "4-6 digits" in c.get("/staff?problem=pin").text
          or "4 to 6 digits" in c.get("/staff?problem=pin").text)
    r = c.post("/staff", data={"name": "Kamala", "role": "worker", "pin": "12"}, follow_redirects=False)
    check("a new person with a bad PIN is not added", "problem=pin" in r.headers.get("location", "")
          and query("select count(*) from staff where name = 'Kamala'") == 0)
    c.post("/staff", data={"name": "Kamala", "role": "worker", "pin": "123456"})
    check("6 digits work", phone(c, "Kamala", "123456") is not None)

check.finish()
