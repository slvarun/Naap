"""Logging in and out."""
import ipaddress

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, db
from ..auth import COOKIE, COOKIE_MAX_AGE, hash_pin, signer
from ..web import templates

router = APIRouter()


async def _active_names():
    return await db.fetch("select name, role from staff where active order by role, name")


@router.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    return templates.TemplateResponse(
        "login.html", {"request": request, "bad": False, "names": await _active_names()}
    )


@router.post("/login")
async def login(request: Request, name: str = Form(""), pin: str = Form("")):
    who = None
    # owner master key: first login, and PIN recovery
    if pin and pin == config.APP_PASSWORD:
        row = await db.fetchrow("select * from staff where role = 'owner' and active limit 1")
        who = {"id": str(row["id"]), "name": row["name"], "role": "owner"} if row \
            else {"id": None, "name": "Owner", "role": "owner"}
    elif name.strip() and pin:
        row = await db.fetchrow(
            "select * from staff where lower(name) = lower($1) and active", name.strip()
        )
        if row and row["pin_hash"] == hash_pin(pin):
            who = {"id": str(row["id"]), "name": row["name"], "role": row["role"]}

    if not who:
        return templates.TemplateResponse(
            "login.html", {"request": request, "bad": True, "names": await _active_names()},
            status_code=401,
        )

    r = RedirectResponse("/", status_code=303)
    r.set_cookie(COOKIE, signer.dumps(who), httponly=True, max_age=COOKIE_MAX_AGE,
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
