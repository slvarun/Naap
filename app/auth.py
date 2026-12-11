"""Who is asking, and whether they may.

Name + PIN, not email + password. Nobody on a shop floor manages a password.
APP_PASSWORD remains an owner master key (see config.py).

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

COOKIE = "s"
COOKIE_MAX_AGE = 60 * 60 * 24 * 90

signer = URLSafeSerializer(config.SESSION_SECRET, "session")
_PIN_SALT = config.SESSION_SECRET.encode()


def hash_pin(pin: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), _PIN_SALT, 120_000).hex()


def pin_ok(pin: str) -> bool:
    """What a PIN may be: 4 to 6 digits. Checked wherever one is set."""
    return pin.isdigit() and 4 <= len(pin) <= 6


def same(a: str, b: str) -> bool:
    """Compare secrets in constant time, so timing reveals nothing."""
    return hmac.compare_digest(a.encode(), b.encode())


def fingerprint(secret: str) -> str:
    """A short stamp of a PIN hash or of APP_PASSWORD, kept in the cookie.
    When the PIN or password changes, the stamp no longer matches and every
    session made with the old one ends. Keyed, so it reveals nothing."""
    return hmac.new(_PIN_SALT, secret.encode(), hashlib.sha256).hexdigest()[:16]


def session_cookie(staff_id: str | None, secret: str, master: bool = False) -> str:
    """Only who signed in and the stamp of how: never the role. The role is
    read from the database on every request (resolve_session), so a removal
    or a role change takes effect on the person's next tap, not in 90 days."""
    return signer.dumps({"id": staff_id, "v": fingerprint(secret), "m": master})


async def resolve_session(request: Request) -> dict | None:
    """Who this request is, checked against the database. None if signed out,
    tampered with, removed, or signed in with a PIN or password since changed."""
    from . import db  # here, not at import: tests import auth before the pool exists
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    try:
        v = signer.loads(raw)
    except BadSignature:
        return None
    if not isinstance(v, dict) or "v" not in v:
        return None  # malformed, or a cookie from before this check existed
    row = None
    if v.get("id"):
        row = await db.fetchrow(
            "select id, name, role, pin_hash from staff where id = $1::uuid and active", v["id"])
    if v.get("m"):
        # the owner's master password: valid while APP_PASSWORD is unchanged
        if not same(v["v"], fingerprint(config.APP_PASSWORD)):
            return None
        if row and row["role"] == "owner":
            return {"id": str(row["id"]), "name": row["name"], "role": "owner"}
        return {"id": None, "name": "Owner", "role": "owner"}
    if not row or not same(v["v"], fingerprint(row["pin_hash"])):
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
