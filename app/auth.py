"""Who is asking, and whether they may.

Two ways in. The owner signs in with the shop password (APP_PASSWORD).
Everyone else signs in with a link the owner sends them on WhatsApp: it works
once, on one phone (links.py, routes/join.py). There are no PINs.

The permission boundary itself lives in the Postgres views; require() is the
gate in front of each route. Every route names its roles — there is no
implicit access.
"""
import hashlib
import hmac

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, URLSafeSerializer

from . import config

OWNER = ("owner",)
OWNER_CUTTER = ("owner", "cutting_master")
ANY_ROLE = ("owner", "cutting_master", "worker")
# Who may sign in with a link. The owner never does: her screens hold money
# and every customer's phone number, so her way in is the shop password.
LINK_ROLES = ("cutting_master", "worker")

COOKIE = "s"
COOKIE_MAX_AGE = 60 * 60 * 24 * 90      # the shop password: 90 days
LINK_COOKIE_MAX_AGE = 60 * 60 * 24 * 400  # a link: as long as a browser keeps a cookie

signer = URLSafeSerializer(config.SESSION_SECRET, "session")
_KEY = config.SESSION_SECRET.encode()


def same(a: str, b: str) -> bool:
    """Compare secrets in constant time, so timing reveals nothing."""
    return hmac.compare_digest(a.encode(), b.encode())


def fingerprint(secret: str) -> str:
    """A short stamp of APP_PASSWORD or of a link, kept in the cookie. When
    the password changes the stamp no longer matches, and every session made
    with the old one ends. Keyed, so it reveals nothing."""
    return hmac.new(_KEY, secret.encode(), hashlib.sha256).hexdigest()[:16]


def password_cookie(staff_id: str | None) -> str:
    """The owner, signed in with the shop password."""
    return signer.dumps({"id": staff_id, "v": fingerprint(config.APP_PASSWORD), "m": True})


def link_cookie(staff_id: str, link_id: str, token_hash: str) -> str:
    """Someone signed in with their link. Only who and which link: never the
    role. Both are read from the database on every request (resolve_session),
    so turning the link off or removing the person ends this at once."""
    return signer.dumps({"id": staff_id, "l": link_id, "v": fingerprint(token_hash)})


async def resolve_session(request: Request) -> dict | None:
    """Who this request is, checked against the database. None if signed
    out, tampered with, removed, or signed in with a link since turned off
    or a shop password since changed."""
    from . import db  # here, not at import: tests import auth before the pool exists
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    try:
        v = signer.loads(raw)
    except BadSignature:
        return None
    if not isinstance(v, dict) or not isinstance(v.get("v"), str):
        return None  # malformed, or a cookie from before these checks existed
    if v.get("m") is True:
        # the shop password: valid while APP_PASSWORD is unchanged
        if not same(v["v"], fingerprint(config.APP_PASSWORD)):
            return None
        row = None
        if v.get("id"):
            row = await db.fetchrow(
                "select id, name from staff where id = $1::uuid and active and role = 'owner'", v["id"])
        if row:
            return {"id": str(row["id"]), "name": row["name"], "role": "owner"}
        return {"id": None, "name": "Owner", "role": "owner"}
    if not (isinstance(v.get("l"), str) and isinstance(v.get("id"), str)):
        return None  # a PIN session from before links: ended
    row = await db.fetchrow(
        """select s.id, s.name, s.role, k.token_hash
             from staff_links k join staff s on s.id = k.staff_id
            where k.id = $1::uuid and s.id = $2::uuid and s.active
              and k.used_at is not null and k.revoked_at is null""",
        v["l"], v["id"])
    if not row or row["role"] not in LINK_ROLES or not same(v["v"], fingerprint(row["token_hash"])):
        return None
    return {"id": str(row["id"]), "name": row["name"], "role": row["role"]}


def session_of(request: Request) -> dict | None:
    """Set once per request by the middleware in main.py, from the database."""
    return getattr(request.state, "who", None)


def require(request: Request, *roles: str) -> dict:
    """Every protected route states which roles may reach it. No implicit access."""
    s = session_of(request)
    if not s:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    if roles and s["role"] not in roles:
        raise HTTPException(status_code=303, headers={"Location": "/"})
    return s
