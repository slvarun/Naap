"""Opening a sign-in link (links.py), and the first screen after it.

GET only shows the page: WhatsApp fetches every link it is sent, to make the
preview, and that must not use the link up. Only the button (POST) does.
"""
import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .. import db, links
from ..auth import ANY_ROLE, COOKIE, LINK_COOKIE_MAX_AGE, LINK_ROLES, link_cookie, require, session_of
from ..web import STATIC_DIR, templates
from .login import cookie_secure

router = APIRouter()
_MANIFEST = STATIC_DIR / "manifest.json"

_LIVE = f"""k.used_at is null and k.revoked_at is null
            and k.created_at > now() - interval '{links.UNUSED_DAYS} days'
            and s.active and s.role::text = any($2::text[])"""


async def _waiting(token: str):
    return await db.fetchrow(
        f"""select k.id, s.name from staff_links k join staff s on s.id = k.staff_id
            where k.token_hash = $1 and {_LIVE}""",
        links.token_hash(token), list(LINK_ROLES))


def _page(request, token, name, status=200):
    return templates.TemplateResponse(
        "join.html", {"request": request, "token": token, "name": name}, status_code=status,
        headers={"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})


@router.get("/join/{token}", response_class=HTMLResponse)
async def join_page(request: Request, token: str):
    if session_of(request):
        # already in on this phone: an iPhone's home-screen icon opens here every time
        return RedirectResponse("/", status_code=303)
    row = await _waiting(token)
    if not row:
        return _page(request, None, None, status=404)
    return _page(request, token, row["name"].split()[0])


@router.get("/join/{token}/app.webmanifest")
async def join_manifest(token: str):
    """On an iPhone the icon must open this link, not the sign-in page: an
    iPhone keeps a home-screen app's sign-in apart from Safari's, so it is
    added first and the link used from inside it."""
    with open(_MANIFEST, encoding="utf-8") as f:
        m = json.load(f)
    m["start_url"] = f"/join/{token}"
    m["id"] = "/"
    return Response(json.dumps(m), media_type="application/manifest+json",
                    headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


@router.post("/join/{token}")
async def join(request: Request, token: str):
    """Use the link: once, on this phone."""
    row = await db.fetchrow(
        f"""update staff_links k set used_at = now(), token = null, device = $3
              from staff s
             where s.id = k.staff_id and k.token_hash = $1 and {_LIVE}
         returning k.id, k.staff_id, k.token_hash""",
        links.token_hash(token), list(LINK_ROLES),
        links.device(request.headers.get("user-agent", "")))
    if not row:
        return _page(request, None, None, status=404)
    r = RedirectResponse("/welcome?new=1", status_code=303)
    r.set_cookie(COOKIE, link_cookie(str(row["staff_id"]), str(row["id"]), row["token_hash"]),
                 httponly=True, max_age=LINK_COOKIE_MAX_AGE, samesite="lax",
                 secure=cookie_secure(request))
    return r


@router.get("/welcome", response_class=HTMLResponse)
async def welcome(request: Request, new: str = ""):
    who = require(request, *ANY_ROLE)
    home = {"owner": "/", "cutting_master": "/cutting"}.get(who["role"], "/mine")
    return templates.TemplateResponse(
        "welcome.html", {"request": request, "who": who, "home": home, "new": new == "1"})

