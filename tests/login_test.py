"""Signing in, and staying signed in only while that is still right.

    python -m tests.login_test

The rules:
  - The owner signs in with the shop password (APP_PASSWORD). The sign-in
    page lists no names.
  - Everyone else signs in with a link the owner sends from People. Opening
    the link uses nothing up (WhatsApp opens every link for its preview);
    tapping "Open on this phone" does, once, on that phone. Unused, it stops
    working after a week. The owner never signs in by link.
  - A session ends on the person's next tap when their link is turned off
    or replaced, they are removed, or they are made owner; and (for the shop
    password) when APP_PASSWORD changes. The role is read from the database
    on every request, never trusted from the cookie.
  - 5 wrong shop passwords lock it for 15 minutes.
"""
from tests.common import Checks, new_link, prepare, query, query_all, sign_in

STAFF = [("Amma", "owner"), ("Suresh", "cutting_master"), ("Padma", "worker"), ("Razia", "worker")]
SHOP_PASSWORD = "shoppass9"
ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"


async def shop(conn):
    for name, role in STAFF:
        await conn.execute("insert into staff (name, role, pin_hash) values ($1, $2::staff_role, 'x')",
                           name, role)


prepare(app_password=SHOP_PASSWORD, session_secret="login-test-secret-0123456789abcdef",
        fixture=shop)

from concurrent.futures import ThreadPoolExecutor  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402
from app import config  # noqa: E402
from app.auth import signer  # noqa: E402
from app.links import token_hash  # noqa: E402
from app.main import app  # noqa: E402
from app.routes import login as login_route  # noqa: E402

check = Checks()
HOST = "testserver.local"  # where the test client keeps its cookies


def password(c, pw):
    return c.post("/login", data={"password": pw}, follow_redirects=False)


def lands(c):
    """Where this phone ends up on opening the app: the role it really has."""
    r = c.get("/", follow_redirects=False)
    return r.headers.get("location", "/board") if r.status_code == 303 else "/board"


def be(c, cookie):
    """Switch the one client to another phone (its cookie, or none). One
    client throughout: each TestClient runs the app's startup, which would
    replace the database pool under the other."""
    c.cookies.clear()
    if cookie:
        c.cookies.set("s", cookie, domain=HOST)


def owner_phone(c):
    be(c, None)
    password(c, SHOP_PASSWORD)
    return c.cookies.get("s")


def use(c, token, ua=None):
    """Tap "Open on this phone" on a fresh phone. That phone's cookie, or None."""
    be(c, None)
    c.post(f"/join/{token}", headers={"user-agent": ua} if ua else {}, follow_redirects=False)
    return c.cookies.get("s")


def staff_id(name):
    return str(query("select id from staff where name = $1 and active", name))


def live_link(name):
    rows = query_all("""select k.* from staff_links k join staff s on s.id = k.staff_id
                         where s.name = $1 and k.revoked_at is null
                         order by k.created_at desc limit 1""", name)
    return rows[0] if rows else None


with TestClient(app, base_url="https://testserver") as c:
    print("\nthe owner: the shop password, and no names on the page")
    page = c.get("/login").text
    check("the sign-in page lists nobody", not any(n in page for n, _ in STAFF))
    check("and tells staff to use their link", "link the shop sent you" in page)
    r = password(c, "wrong")
    check("a wrong shop password is refused", r.status_code == 401 and "s" not in r.cookies)
    check("and the page says so", "isn't the shop password" in r.text)
    r = c.post("/login", data={"name": "Padma", "pin": SHOP_PASSWORD}, follow_redirects=False)
    check("the old name-and-PIN form signs no one in", r.status_code == 401)
    r = password(c, SHOP_PASSWORD)
    check("the shop password signs the owner in", r.status_code == 303 and lands(c) == "/board")
    c.get("/logout")
    check("after logout the app asks to sign in", lands(c) == "/login")
    login_route._wrong.clear()

    print("\nadding someone makes their link, ready to send")
    owner = owner_phone(c)
    r = c.post("/staff", data={"name": "Kamala Devi", "role": "worker", "phone": "+91 98480 12345"},
               follow_redirects=False)
    kid = staff_id("Kamala Devi")
    check("added, back to People with her link to send", r.status_code == 303
          and f"sent={kid}" in r.headers.get("location", ""))
    k = live_link("Kamala Devi")
    check("one link made, unused", k is not None and k["used_at"] is None and bool(k["token"]))
    check("the database keeps the token's hash", k["token_hash"] == token_hash(k["token"]))
    check("her phone saved as 10 digits",
          query("select phone from staff where id = $1::uuid", kid) == "9848012345")
    people = c.get(f"/staff?sent={kid}").text
    check("People offers it in WhatsApp, to her number",
          "Send Kamala's link on WhatsApp" in people and "wa.me/919848012345?text=" in people)
    check("the message carries the link, over https", f"https%3A//testserver/join/{k['token']}" in people)
    check("and says it is not opened yet", "Link ready, not opened yet" in people)
    check("and offers it to copy, the plain link",
          f'data-copy="https://testserver/join/{k['token']}"' in people)
    r = c.post("/staff", data={"name": "kamala devi", "role": "worker"}, follow_redirects=False)
    check("the same name again is refused", "problem=taken" in r.headers.get("location", ""))
    r = c.post("/staff", data={"name": "Boss", "role": "owner"}, follow_redirects=False)
    check("an owner can't be added with a link", r.status_code == 400
          and query("select count(*) from staff where name = 'Boss'") == 0)

    print("\nopening the link uses nothing up; tapping Open does, once")
    token = k["token"]
    be(c, None)
    r = c.get(f"/join/{token}")
    check("opening it shows her page", r.status_code == 200 and "Hello Kamala" in r.text
          and "Open on this phone" in r.text)
    check("kept out of search engines", r.headers.get("x-robots-tag") == "noindex")
    c.get(f"/join/{token}")
    check("opened twice (as WhatsApp's preview does): still unused",
          query("select used_at from staff_links where token_hash = $1", token_hash(token)) is None)
    check("and nobody is signed in by opening it", "s" not in c.cookies and lands(c) == "/login")
    kamala = use(c, token, ANDROID)
    check("tapping Open signs her in", kamala is not None)
    check("as a worker", lands(c) == "/mine")
    r = c.get("/welcome?new=1")
    check("the welcome page offers the home screen", r.status_code == 200
          and "You're in, Kamala" in r.text and "Add to home screen" in r.text)
    check("and never moves on by itself (it once jumped to /mine)",
          "location.replace" not in r.text and "location.href" not in r.text and 'href="/mine"' in r.text)
    used = query_all("select * from staff_links where token_hash = $1", token_hash(token))[0]
    check("the link is marked used, with the phone",
          used["used_at"] is not None and used["device"] == "Android, Chrome")
    check("and its token is gone from the database", used["token"] is None)
    check("the cookie does not hold a role", "role" not in signer.loads(kamala))
    be(c, owner)
    check("People shows where she's signed in", "Signed in on Android, Chrome" in c.get("/staff").text)
    check("the same link on a second phone: refused", use(c, token) is None)
    r = c.get(f"/join/{token}")
    check("and the link now says it doesn't work",
          r.status_code == 404 and "doesn't work any more" in r.text)
    check("a made-up link: refused", use(c, "made-up-token") is None)
    be(c, kamala)
    r = c.get(f"/join/{token}", follow_redirects=False)
    check("on her own phone the used link just opens the app (an iPhone icon starts there)",
          r.status_code == 303 and r.headers.get("location") == "/")

    print("\nthe cookie cannot be forged or carry a role")
    be(c, kamala[:-2] + ("AA" if not kamala.endswith("AA") else "BB"))
    check("a tampered cookie is refused", lands(c) == "/login")
    v = signer.loads(kamala)
    be(c, signer.dumps({**v, "v": "0" * 16}))
    check("a wrong link stamp is refused", lands(c) == "/login")
    be(c, signer.dumps({"id": staff_id("Padma"), "l": v["l"], "v": v["v"]}))
    check("her link under someone else's name is refused", lands(c) == "/login")
    be(c, signer.dumps({"id": kid, "v": v["v"], "m": False}))
    check("a PIN-era cookie (no link) is refused", lands(c) == "/login")
    be(c, signer.dumps({"id": kid, "v": "0" * 16, "m": True}))
    check("a 'shop password' cookie with a wrong stamp is refused", lands(c) == "/login")
    be(c, signer.dumps({"id": kid, "name": "Kamala", "role": "owner"}))
    check("a signed cookie claiming 'owner' is refused", lands(c) == "/login")
    be(c, signer.dumps("owner"))
    check("a signed non-session value is refused", lands(c) == "/login")

    print("\nthe owner turns a link off, or sends a new one")
    be(c, owner)
    c.post(f"/staff/{kid}/link/off")
    be(c, kamala)
    check("turned off: her phone is signed out on its next tap", lands(c) == "/login")
    be(c, owner)
    check("People says she can't get in", "can't get in" in c.get("/staff").text)
    c.post(f"/staff/{kid}/link")
    first = live_link("Kamala Devi")["token"]
    c.post(f"/staff/{kid}/link")
    second = live_link("Kamala Devi")["token"]
    check("a newer link turns off one never opened", use(c, first) is None)
    kamala = use(c, second)
    check("the newest works", kamala is not None and lands(c) == "/mine")
    be(c, owner)
    c.post(f"/staff/{kid}/link")
    be(c, kamala)
    check("sending a new link signs the old phone out", lands(c) == "/login")
    kamala = use(c, live_link("Kamala Devi")["token"])
    check("and the new phone is in", kamala is not None and lands(c) == "/mine")

    print("\nthe role comes from the database, on every tap")
    be(c, owner)
    c.post(f"/staff/{kid}", data={"role": "cutting_master", "phone": "9848012345"})
    be(c, kamala)
    check("made cutting master: her next tap has the new role", lands(c) == "/cutting")
    be(c, owner)
    c.post(f"/staff/{kid}", data={"role": "worker", "phone": "9848012345"})
    be(c, kamala)
    check("and back to worker: the cutting queue is closed again",
          c.get("/cutting", follow_redirects=False).headers.get("location") == "/")
    be(c, owner)
    c.post(f"/staff/{kid}", data={"role": "owner", "phone": ""})
    be(c, kamala)
    check("made owner: her link ends (an owner uses the shop password)", lands(c) == "/login")
    be(c, owner)
    r = c.post(f"/staff/{kid}/link", follow_redirects=False)
    check("and no link can be made for an owner", r.status_code == 404)
    query("insert into staff_links (staff_id, token_hash, token) values ($1::uuid, $2, 'x')",
          staff_id("Amma"), token_hash("owner-link"))
    check("a link for an owner, however made, signs no one in", use(c, "owner-link") is None)
    be(c, owner)
    c.post(f"/staff/{kid}", data={"role": "worker", "phone": ""})

    suresh = use(c, new_link("Suresh"))
    check("the cutting master signs in by link too", suresh is not None and lands(c) == "/cutting")
    be(c, owner)
    c.post(f"/staff/{staff_id('Suresh')}/remove")
    be(c, suresh)
    check("owner removes Suresh: his session ends at once", lands(c) == "/login")
    check("and his link is off", query(
        "select count(*) from staff_links k join staff s on s.id = k.staff_id "
        "where s.name = 'Suresh' and k.revoked_at is null") == 0)

    print("\nan unused link stops working after a week")
    be(c, owner)
    c.post(f"/staff/{staff_id('Razia')}/link")
    old = live_link("Razia")["token"]
    query("update staff_links set created_at = now() - interval '8 days' where token_hash = $1",
          token_hash(old))
    be(c, None)
    check("a week-old link: its page says so", "doesn't work any more" in c.get(f"/join/{old}").text)
    check("and it signs no one in", use(c, old) is None)
    be(c, owner)
    check("People says to send a new one", "stopped working" in c.get("/staff").text)

    print("\nthe shop password changing ends the owner's sessions, not the links")
    padma = use(c, new_link("Padma"))
    real = config.APP_PASSWORD
    try:
        config.APP_PASSWORD = "a-new-shop-password"
        be(c, owner)
        check("password sessions made with the old one end", lands(c) == "/login")
        check("the old shop password no longer works", password(c, real).status_code == 401)
        check("the new one does", password(c, "a-new-shop-password").status_code == 303)
        be(c, padma)
        check("Padma's link is unaffected", lands(c) == "/mine")
    finally:
        config.APP_PASSWORD = real
        login_route._wrong.clear()

    print("\nguessing the shop password is stopped")
    be(c, None)
    for i in range(4):
        password(c, f"guess{i}")
    r = password(c, "guess9")
    check("5th wrong try locks it", "Too many wrong tries" in r.text)
    r = password(c, SHOP_PASSWORD)
    check("locked: even the right one is refused", r.status_code == 429 and "s" not in r.cookies)
    be(c, padma)
    check("people signed in by link are not affected", lands(c) == "/mine")
    for key in list(login_route._wrong):  # 15 minutes pass
        login_route._wrong[key] = [t - login_route.WINDOW - 1 for t in login_route._wrong[key]]
    be(c, None)
    check("after 15 minutes the right password works again", password(c, SHOP_PASSWORD).status_code == 303)
    be(c, None)
    password(c, "wrong")
    password(c, SHOP_PASSWORD)
    check("a successful sign-in clears the count", not login_route._wrong)
    # 20 guesses at the same moment: each counted before the next is checked
    be(c, None)
    with ThreadPoolExecutor(max_workers=20) as pool:
        codes = list(pool.map(lambda i: password(c, f"guess-{i}").status_code, range(20)))
    check("guesses sent all at once still stop after 5",
          codes.count(401) <= login_route.TRIES and codes.count(429) >= 20 - login_route.TRIES, codes)
    login_route._wrong.clear()

    print("\nthe app can be installed on a phone")
    be(c, None)
    m = c.get("/static/manifest.json").json()
    check("the manifest opens the app full screen, from the start",
          m["display"] == "standalone" and m["start_url"] == "/" and m["short_name"])
    sizes = {(i["sizes"], i["purpose"]) for i in m["icons"]}
    check("icons at 192 and 512, plain and maskable",
          {("192x192", "any"), ("512x512", "any"), ("192x192", "maskable"), ("512x512", "maskable")} <= sizes)
    check("every icon is there", all(c.get(i["src"]).status_code == 200 for i in m["icons"]))
    r = c.get("/sw.js")
    check("the service worker is served at the root, never cached stale",
          r.status_code == 200 and "javascript" in r.headers["content-type"]
          and r.headers.get("cache-control") == "no-cache")
    check("and keeps only the offline page", "caches.match(OFFLINE)" in r.text and 'method !== "GET"' in r.text)
    r = c.get("/offline")
    check("the offline page needs no sign-in", r.status_code == 200 and "No connection" in r.text)
    check("a favicon", c.get("/favicon.ico").status_code == 200)
    page = c.get("/login").text
    check("every page links the manifest and the install script",
          'rel="manifest"' in page and "/static/install.js" in page and "apple-touch-icon" in page)
    be(c, padma)
    check("the sidebar's 'Add to home screen' waits for the browser's offer",
          "data-install-app hidden" in c.get("/mine").text)

    print("\nsigned-out pages")
    be(c, None)
    r = c.get("/welcome", follow_redirects=False)
    check("the welcome page needs a sign-in", r.headers.get("location") == "/login")
    r = sign_in(c, "Razia")
    check("a link sign-in lands on the welcome page", r.headers.get("location") == "/welcome?new=1")

check.finish()
