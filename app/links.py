"""Sign-in links for staff (008). No PINs.

A link holds a long random token. The database keeps its sha256, and the
token itself only until first use, so the owner can send an unused link
again. A link:
  - works once: "Open on this phone" ties it to that phone and clears it;
  - expires unused after UNUSED_DAYS;
  - is one per person: a new link turns off the old one, and the phone that
    used it is signed out on its next tap.
Opening the link only shows a page with a button (routes/join.py): WhatsApp
fetches every link it is sent, to make the preview, and must not use it up.
"""
import hashlib
import ipaddress
import secrets
import urllib.parse

from fastapi import Request

from . import config, db
from .helpers import wa_number

UNUSED_DAYS = 7


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def issue(staff_id: str) -> str:
    """A new link for this person, turning off any they had. The token."""
    token = secrets.token_urlsafe(24)
    async with db.conn() as c, c.transaction():
        await c.execute(
            "update staff_links set revoked_at = now() where staff_id = $1 and revoked_at is null",
            staff_id)
        await c.execute(
            "insert into staff_links (staff_id, token_hash, token) values ($1, $2, $3)",
            staff_id, token_hash(token), token)
    return token


async def turn_off(staff_id: str) -> None:
    """Their link stops working, and the phone using it is signed out."""
    await db.execute(
        "update staff_links set revoked_at = now(), token = null "
        "where staff_id = $1 and revoked_at is null", staff_id)


def device(user_agent: str) -> str:
    """'Android, Chrome': enough for the owner to recognise a phone."""
    ua = user_agent or ""
    system = ("iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else
              "Android" if "Android" in ua else "Windows" if "Windows" in ua else
              "Mac" if "Macintosh" in ua else "a phone")
    browser = ("WhatsApp" if "WhatsApp" in ua else "Samsung Internet" if "SamsungBrowser" in ua else
               "Edge" if "Edg/" in ua else "Chrome" if ("Chrome/" in ua or "CriOS" in ua) else
               "Firefox" if ("Firefox" in ua or "FxiOS" in ua) else "Safari" if "Safari" in ua else "")
    return f"{system}, {browser}" if browser else system


def public_url(request: Request, path: str) -> str:
    """The address a phone will open. https, except on the laptop or the
    home Wi-Fi (LAN_TESTING), where the app is reached over plain http.
    Render's proxy speaks http to the app, so request.url says http there."""
    host = request.url.netloc
    name = request.url.hostname or ""
    local = name == "localhost"
    try:
        ip = ipaddress.ip_address(name)
        local = local or ip.is_private or ip.is_loopback
    except ValueError:
        pass
    scheme = request.url.scheme if local else "https"
    return f"{scheme}://{host}{path}"


def message(request: Request, name: str, token: str) -> str:
    """What she sends them, by WhatsApp or any other app. Never sent by the app."""
    first = name.split()[0] if name.strip() else name
    return (f"Hello {first}, this is your link for {config.SHOP_NAME} orders.\n\n"
            "Open it on your own phone and tap \"Open on this phone\". It works once, "
            "on one phone, so please don't forward it.\n\n"
            + public_url(request, f"/join/{token}"))


def whatsapp(request: Request, name: str, phone: str | None, token: str) -> str:
    """The message, ready in her WhatsApp: she taps Send."""
    to = wa_number(phone) if phone else ""
    return f"https://wa.me/{to}?text=" + urllib.parse.quote(message(request, name, token))
