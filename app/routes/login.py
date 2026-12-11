"""Logging in and out."""
import asyncio
import ipaddress
import time

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, db
from ..auth import COOKIE, COOKIE_MAX_AGE, hash_pin, same, session_cookie
from ..web import templates

router = APIRouter()


async def _active_names():
    return await db.fetch("select name, role from staff where active order by role, name")


# Wrong tries per name: 5 in 15 minutes locks that name for 15 minutes,
# even for the right PIN, so a 4-digit PIN can't be guessed by trying them
# all. Other people can still sign in. Kept in memory: one app process
# (Render runs one); a restart forgets the count.
TRIES, WINDOW = 5, 15 * 60
_wrong: dict[str, list[float]] = {}
# One sign-in at a time, from "is it locked?" to "count the wrong try": the
# check waits on the database, and guesses sent all at once must not all pass
# it before any is counted. A shop's handful of sign-ins never notice.
# One lock per event loop: a lock belongs to the loop it first waited on, and
# the tests start the app more than once.
_turns: dict[int, asyncio.Lock] = {}


def _one_at_a_time() -> asyncio.Lock:
    loop = id(asyncio.get_running_loop())
    if loop not in _turns:
        _turns.clear()  # a loop that has ended needs no lock
        _turns[loop] = asyncio.Lock()
    return _turns[loop]


def _recent(key: str) -> list[float]:
    now = time.monotonic()
    kept = [t for t in _wrong.pop(key, []) if now - t < WINDOW]
    if kept:  # never keep an empty entry: made-up names must not fill memory
        _wrong[key] = kept
    return kept


def _count_wrong(key: str) -> None:
    _wrong[key] = _recent(key) + [time.monotonic()]


def unlock(key: str) -> None:
    _wrong.pop(key, None)


def locked(key: str) -> bool:
    return len(_recent(key)) >= TRIES


def _page(request: Request, names, problem: str, chosen: str = "", status: int = 401):
    return templates.TemplateResponse(
        "login.html",
        {"request": request, "problem": problem, "names": names, "chosen": chosen},
        status_code=status,
    )


@router.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    return _page(request, await _active_names(), "", status=200)


@router.post("/login")
async def login(request: Request, name: str = Form(""), pin: str = Form("")):
    name, pin = name.strip(), pin.strip()
    names = await _active_names()
    # "The owner" (no name) signs in with APP_PASSWORD and nothing else.
    # A person's name signs in with that person's PIN and nothing else: the
    # owner's password never stands in for someone else's PIN.
    key = "owner-password" if not name else "staff:" + name.lower()
    async with _one_at_a_time():
        if locked(key):
            return _page(request, names, "locked", name, status=429)
        cookie, row = None, None
        if not pin:
            pass
        elif not name:
            if same(pin, config.APP_PASSWORD):
                row = await db.fetchrow(
                    "select id from staff where role = 'owner' and active order by created_at limit 1")
                cookie = session_cookie(str(row["id"]) if row else None, config.APP_PASSWORD, master=True)
        else:
            row = await db.fetchrow(
                "select id, pin_hash from staff where lower(name) = lower($1) and active", name)
            # hash even when the name is unknown, so timing doesn't tell names apart
            tried = hash_pin(pin)
            if row and same(tried, row["pin_hash"]):
                cookie = session_cookie(str(row["id"]), row["pin_hash"])

        if not cookie:
            if not name or row:  # only real accounts are counted (and so remembered)
                _count_wrong(key)
            return _page(request, names, "locked" if locked(key) else "bad", name)

        _wrong.pop(key, None)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(COOKIE, cookie, httponly=True, max_age=COOKIE_MAX_AGE,
                 samesite="lax", secure=cookie_secure(request))
    return r


def cookie_secure(request: Request) -> bool:
    """Secure always, except LAN_TESTING on a home-network or local address
    reached over plain http (a phone testing against the laptop)."""
    if not config.LAN_TESTING or request.url.scheme == "https":
        return True
    host = request.url.hostname or ""
    try:
        ip = ipaddress.ip_address(host)
        return not (ip.is_private or ip.is_loopback)
    except ValueError:
        return host != "localhost"


@router.get("/logout")
async def logout():
    r = RedirectResponse("/login", status_code=303)
    r.delete_cookie(COOKIE)
    return r
