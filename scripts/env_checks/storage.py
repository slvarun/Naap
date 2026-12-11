"""Checks 3 to 5: the Supabase key, the project it belongs to, and the
photo bucket."""
import base64
import json
from urllib.parse import urlsplit

import httpx

from app.storage import auth_headers  # the app's own header logic

from .report import SB_KEYS, SB_STORAGE, Report, err, project_ref_from_url

def describe_key(key: str) -> tuple[str, str | None, str | None]:
    """(kind, problem, project ref) without revealing the key."""
    if key.startswith("sb_secret_"):
        return "sb_secret_ key (sent as apikey header)", None, None
    if key.startswith("sb_publishable_"):
        return "publishable key", ("this is the PUBLISHABLE key, which is safe for browsers "
                                   "and cannot read a private bucket. Use a secret key "
                                   f"(sb_secret_...): {SB_KEYS}."), None
    if key.startswith("ey") and key.count(".") == 2:
        try:
            body = key.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        except Exception:  # noqa: BLE001
            return "legacy JWT", "looks like a JWT but does not decode; copy it again.", None
        role, ref = claims.get("role"), claims.get("ref")
        if role != "service_role":
            return "legacy JWT", (f"this is the {role!r} JWT, not service_role. Use a secret "
                                  f"key (sb_secret_...): {SB_KEYS}."), ref
        return "legacy service_role JWT (sent as apikey + Bearer)", None, ref
    return "unrecognised key", ("SUPABASE_SERVICE_KEY is neither sb_secret_... nor a JWT. "
                                f"Copy it again: {SB_KEYS}."), None


def check_storage(r: Report, env: dict, db_ref: str | None) -> None:
    base = env.get("SUPABASE_URL", "").strip().rstrip("/")
    key = env.get("SUPABASE_SERVICE_KEY", "").strip()
    bucket = env.get("SUPABASE_BUCKET", "intake").strip() or "intake"

    # 3. reachable
    C = "url"
    if not base:
        r.fail(C, "SUPABASE_URL is not set. Supabase → Project Settings → Data API → Project URL.")
        return skip_storage(r, "SUPABASE_URL")
    p = urlsplit(base)
    if p.scheme != "https" or not p.hostname or "xxxx" in base or "PROJECT-REF" in base:
        r.fail(C, "SUPABASE_URL should be https://<project-ref>.supabase.co "
                  "(Supabase → Project Settings → Data API → Project URL).")
        return skip_storage(r, "SUPABASE_URL")
    if p.path not in ("", "/"):
        r.fail(C, f"SUPABASE_URL has a path ({p.path}). Use only https://<ref>.supabase.co, "
                  "without /rest/v1 or /storage/v1.")
        return skip_storage(r, "SUPABASE_URL")
    url_ref = project_ref_from_url(base)

    client = httpx.Client(timeout=15)
    try:
        try:
            resp = client.get(f"{base}/storage/v1/bucket")  # no key: only "is anyone there"
        except httpx.ConnectError as e:
            r.fail(C, f"cannot reach {p.hostname}: {err(e)}. Check the project ref in SUPABASE_URL.")
            return skip_storage(r, "SUPABASE_URL")
        except httpx.HTTPError as e:
            r.fail(C, f"cannot reach {p.hostname}: {err(e)}")
            return skip_storage(r, "SUPABASE_URL")
        if resp.status_code >= 500:
            r.fail(C, f"{p.hostname} answered HTTP {resp.status_code}. The project may be paused "
                      "(Supabase dashboard → Restore project).")
            return skip_storage(r, "SUPABASE_URL")
        r.ok(C, f"{p.hostname} reachable")
        if db_ref and url_ref and db_ref != url_ref:
            r.fail(C, f"DATABASE_URL is project {db_ref} but SUPABASE_URL is project {url_ref}. "
                      "Both must come from the same Supabase project.")

        # 4. the key
        C = "key"
        if not key:
            r.fail(C, f"SUPABASE_SERVICE_KEY is not set. {SB_KEYS}.")
            return skip_storage(r, "SUPABASE_SERVICE_KEY", from_check=5)
        kind, problem, key_ref = describe_key(key)
        if problem:
            r.fail(C, problem)
            return skip_storage(r, "SUPABASE_SERVICE_KEY", from_check=5)
        if key_ref and url_ref and key_ref != url_ref:
            r.fail(C, f"the JWT belongs to project {key_ref}, SUPABASE_URL is {url_ref}.")
            return skip_storage(r, "SUPABASE_SERVICE_KEY", from_check=5)
        resp = client.get(f"{base}/storage/v1/bucket", headers=auth_headers(key))
        if resp.status_code in (401, 403):
            r.fail(C, f"storage rejected the {kind} (HTTP {resp.status_code}). It may be revoked "
                      f"or from another project. {SB_KEYS}.")
            return skip_storage(r, "SUPABASE_SERVICE_KEY", from_check=5)
        if resp.status_code != 200:
            r.fail(C, f"storage answered HTTP {resp.status_code} to the {kind}.")
            return skip_storage(r, "SUPABASE_SERVICE_KEY", from_check=5)
        names = [b.get("name") or b.get("id") for b in resp.json()]
        r.ok(C, f"{kind} accepted by the storage API")

        # 5. the bucket, and that it is private
        C = "bucket"
        resp = client.get(f"{base}/storage/v1/bucket/{bucket}", headers=auth_headers(key))
        info = resp.json() if resp.headers.get("content-type", "").startswith("application/json") \
            else {}
        if resp.status_code != 200 or "public" not in info:
            have = ", ".join(sorted(map(str, names))) or "none"
            r.fail(C, f"bucket {bucket!r} not found (buckets in this project: {have}). Create it "
                      f"as PRIVATE in {SB_STORAGE} → New bucket, or fix SUPABASE_BUCKET.")
        elif info["public"]:
            r.fail(C, f"bucket {bucket!r} is PUBLIC: anyone with a file's link can open "
                      "customers' measurement slips and photos of their clothes. "
                      f"{SB_STORAGE} → {bucket} → Edit bucket → turn off 'Public bucket'.")
        else:
            r.ok(C, f"bucket {bucket!r} exists and is private")
    finally:
        client.close()


def skip_storage(r: Report, because: str, from_check: int = 4) -> None:
    if from_check <= 4:
        r.fail("key", f"not checked: fix {because} first")
    r.fail("bucket", f"not checked: fix {because} first")
