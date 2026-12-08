"""Photo storage in a private Supabase bucket.

Nothing is ever served from a public URL: these are customers' measurement
slips and pictures of their own clothes. Every read goes through a
short-lived signed link.

On API keys: Supabase replaced the service_role JWT with opaque secret keys
(sb_secret_...). Those are NOT JWTs and must travel in the `apikey` header —
putting one in `Authorization: Bearer` returns 401. Legacy JWT keys still
want both headers. We detect which we were given and send the right ones,
so either key works.
"""
import os
import uuid
from datetime import date

import httpx

BASE = os.environ.get("SUPABASE_URL", "").rstrip("/")
KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
BUCKET = os.environ.get("SUPABASE_BUCKET", "intake")


def _is_legacy_jwt(key: str) -> bool:
    # JWTs are three base64 segments and start with the encoded '{"alg"...'
    return key.startswith("ey") and key.count(".") == 2


def auth_headers(key: str = None) -> dict:
    k = KEY if key is None else key
    if not k:
        return {}
    h = {"apikey": k}
    if _is_legacy_jwt(k):
        h["Authorization"] = f"Bearer {k}"
    return h


class StorageError(RuntimeError):
    """Raised so an upload failure is loud rather than a missing photo."""


def _key(prefix: str, filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower() or ".jpg"
    return f"{prefix}/{date.today():%Y/%m}/{uuid.uuid4().hex}{ext}"


async def upload(prefix: str, filename: str, data: bytes, content_type: str) -> str:
    """Store bytes, return the object key to save in the database."""
    key = _key(prefix, filename)
    url = f"{BASE}/storage/v1/object/{BUCKET}/{key}"
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            url,
            content=data,
            headers={**auth_headers(), "Content-Type": content_type or "image/jpeg"},
        )
        if r.status_code >= 400:
            raise StorageError(
                f"Upload failed ({r.status_code}). "
                f"Check SUPABASE_SERVICE_KEY and that the '{BUCKET}' bucket exists."
            )
    return key


async def signed_url(key: str, seconds: int = 3600) -> str | None:
    """A temporary link to one object. Regenerated on every page view."""
    if not key:
        return None
    url = f"{BASE}/storage/v1/object/sign/{BUCKET}/{key}"
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(url, json={"expiresIn": seconds}, headers=auth_headers())
        if r.status_code != 200:
            return None
        return BASE + "/storage/v1" + r.json()["signedURL"]


async def delete(keys: list[str]) -> bool:
    """Remove objects for good. Best effort: the database rows are already
    gone, so a failure only leaves an unreachable file behind."""
    keys = [k for k in keys if k]
    if not keys:
        return True
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.request("DELETE", f"{BASE}/storage/v1/object/{BUCKET}",
                                     json={"prefixes": keys}, headers=auth_headers())
        return r.status_code < 400
    except Exception:
        return False


async def check() -> tuple[bool, str]:
    """Used by /healthz so a broken key shows up before she loses a photo."""
    if not BASE or not KEY:
        return False, "SUPABASE_URL or SUPABASE_SERVICE_KEY not set"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(
                f"{BASE}/storage/v1/bucket/{BUCKET}", headers=auth_headers()
            )
        if r.status_code == 200:
            return True, "ok"
        if r.status_code in (401, 403):
            return False, f"storage rejected the key ({r.status_code})"
        if r.status_code == 404:
            return False, f"bucket '{BUCKET}' not found"
        return False, f"storage returned {r.status_code}"
    except Exception as e:
        return False, f"storage unreachable: {type(e).__name__}"
