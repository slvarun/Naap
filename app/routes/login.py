"""The owner's sign-in (the shop password), and signing out.

Staff never come here: they sign in with a link (join.py). The page lists
no names, so a stranger who finds it learns nothing about who works here."""
import asyncio
import ipaddress
import time

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, db
from ..auth import COOKIE, COOKIE_MAX_AGE, password_cookie, same
from ..web import templates

router = APIRouter()


# Wrong tries: 5 in 15 minutes locks the shop password for 15 minutes, even
# the right one, so it can't be guessed by trying many. Kept in memory: one
# app process (Render runs one); a restart forgets the count.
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
    if kept:  # never keep an empty entry
        _wrong[key] = kept
    return kept


def _count_wrong(key: str) -> None:
    _wrong[key] = _recent(key) + [time.monotonic()]


def locked(key: str) -> bool:
    return len(_recent(key)) >= TRIES


def _page(request: Request, problem: str, status: int = 401):
    return templates.TemplateResponse(
        "login.html", {"request": request, "problem": problem}, status_code=status)


@router.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    return _page(request, "", status=200)


@router.post("/login")
async def login(request: Request, password: str = Form("")):
    key = "owner-password"
    async with _one_at_a_time():
        if locked(key):
            return _page(request, "locked", status=429)
        if not (password and same(password, config.APP_PASSWORD)):
            _count_wrong(key)
            return _page(request, "locked" if locked(key) else "bad")
        _wrong.pop(key, None)
    row = await db.fetchrow(
        "select id from staff where role = 'owner' and active order by created_at limit 1")
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(COOKIE, password_cookie(str(row["id"]) if row else None), httponly=True,
                 max_age=COOKIE_MAX_AGE, samesite="lax", secure=cookie_secure(request))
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
