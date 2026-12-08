"""Who is asking, and whether they may.

Name + PIN, not email + password. Nobody on a shop floor manages a password.
APP_PASSWORD remains an owner master key (see config.py).

The permission boundary itself lives in the Postgres views; require() is the
gate in front of each route. Every route names its roles — there is no
implicit access.
"""
import hashlib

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


def session_of(request: Request) -> dict | None:
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    try:
        v = signer.loads(raw)
        return v if isinstance(v, dict) else {"role": "owner", "name": "Owner", "id": None}
    except BadSignature:
        return None


def require(request: Request, *roles: str) -> dict:
    """Every protected route states which roles may reach it. No implicit access."""
    s = session_of(request)
    if not s:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    if roles and s["role"] not in roles:
        raise HTTPException(status_code=303, headers={"Location": "/"})
    return s
