"""Check an env file's live credentials before they go into Render.

    python scripts/check_env.py                         # reads .env
    python scripts/check_env.py --env-file .env.render  # the values meant for Render

Render's dashboard is configured by hand and render.yaml is not used, so
nothing else verifies these. Each check runs on its own and prints one line:
PASS, WARN (works, but fix it) or FAIL (will break), with where to fix it.
Exits 1 if anything FAILs.

Only the file is read; variables already set in your shell are ignored, so
what is checked is exactly what you will paste.

Read-only: it connects and looks, and never writes to the database or the
bucket. It never prints a secret. Every line is also passed through a
redactor that blanks out each secret value, in case a library echoes one.
"""
import asyncio
import base64
import json
import pathlib
import socket
import sys
from urllib.parse import unquote, urlsplit

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so `python scripts/check_env.py` works
    sys.path.insert(0, str(ROOT))

import asyncpg  # noqa: E402
import httpx  # noqa: E402

from app.storage import auth_headers  # noqa: E402  the app's own header logic
from scripts.localdb import read_env_file  # noqa: E402

# Values copied from .env.example, plus the code's fallback in app/config.py
EXAMPLE_DEFAULTS = {"change-me", "generate-a-long-random-string", "dev-secret", ""}

# What each migration leaves behind, so a gap names the file to run.
MIGRATIONS = {
    "001_init.sql": {
        "tables": ["customers", "measurement_slips", "orders", "received_items", "status_log"],
        "views": ["live_orders", "outstanding"],
        "columns": [],
    },
    "002_staff.sql": {
        "tables": ["staff"],
        "views": ["worker_queue", "cutting_queue"],
        "columns": [("orders", "assigned_to"), ("orders", "cut_at"), ("orders", "cut_by"),
                    ("status_log", "by_staff")],
    },
    "003_worker_loop.sql": {
        "tables": [],
        "views": ["off_site_now"],
        "columns": [("orders", "off_site"), ("orders", "off_site_since"),
                    ("worker_queue", "off_site"), ("cutting_queue", "off_site")],
    },
    "004_order_photos_and_one_save.sql": {
        "tables": [],
        "views": [],
        "columns": [("measurement_slips", "order_id"), ("orders", "intake_token")],
    },
}

SB_DB = "Supabase → Project Settings → Database → Connection string → Transaction pooler"
SB_KEYS = "Supabase → Project Settings → API Keys → Secret keys"
SB_STORAGE = "Supabase → Storage"


class Report:
    def __init__(self, secrets: list[str]):
        # longest first, so a secret containing another is blanked whole.
        # Supabase's placeholder is not a secret, and the message must name it.
        not_secret = {"[YOUR-PASSWORD]", "YOUR-PASSWORD"}
        self.secrets = sorted({s for s in secrets if s and len(s) >= 4 and s not in not_secret},
                              key=len, reverse=True)
        self.failed = False

    def redact(self, text: str) -> str:
        for s in self.secrets:
            text = text.replace(s, "***")
        return text

    def line(self, level: str, check: str, msg: str) -> None:
        if level == "FAIL":
            self.failed = True
        print(self.redact(f"{level:4}  {check:9} {msg}"))

    def ok(self, check, msg): self.line("PASS", check, msg)
    def warn(self, check, msg): self.line("WARN", check, msg)
    def fail(self, check, msg): self.line("FAIL", check, msg)


def err(e: BaseException) -> str:
    """An exception as text. Still goes through the redactor when printed."""
    s = str(e).strip().splitlines()[0] if str(e).strip() else ""
    return f"{type(e).__name__}: {s}" if s else type(e).__name__


def project_ref_from_db(host: str, user: str) -> str | None:
    if host.startswith("db.") and host.endswith(".supabase.co"):   # direct
        return host.split(".")[1]
    if user.startswith("postgres."):                                # pooler
        return user.split(".", 1)[1]
    return None


def project_ref_from_url(url: str) -> str | None:
    host = urlsplit(url).hostname or ""
    return host.split(".")[0] if host.endswith(".supabase.co") else None


# ------------------------------------------------------------ 1 + 2: database

def parse_database_url(r: Report, url: str):
    """Return (dsn, host, port, user) if it is safe to try connecting, else None."""
    C = "database"
    if not url:
        r.fail(C, f"DATABASE_URL is not set. Copy it from {SB_DB}.")
        return None
    if not url.startswith(("postgresql://", "postgres://")):
        r.fail(C, "DATABASE_URL must start with postgresql:// — paste the URI form, "
                  f"not the parameters form. {SB_DB}.")
        return None
    if "PROJECT-REF" in url:
        r.fail(C, "DATABASE_URL still has the PROJECT-REF placeholder from .env.example. "
                  f"Copy the whole string from {SB_DB}.")
        return None
    if "[YOUR-PASSWORD]" in url:
        r.fail(C, "DATABASE_URL still has the literal [YOUR-PASSWORD] placeholder. Replace "
                  "it, brackets included, with the database password (Supabase → Project "
                  "Settings → Database → Reset database password if you don't have it).")
        return None

    rest = url.split("://", 1)[1]
    if "#" in rest:
        r.fail(C, "DATABASE_URL contains '#'. In a password it must be written %23, otherwise "
                  "everything after it is dropped as a URL fragment. Edit the password part "
                  "of DATABASE_URL.")
        return None
    authority = rest.split("/", 1)[0]
    if authority.count("@") > 1:
        r.fail(C, "DATABASE_URL has more than one '@' before the host. An '@' in the password "
                  "must be written %40. Edit the password part of DATABASE_URL.")
        return None
    if "@" not in authority:
        if "@" in rest:
            r.fail(C, "DATABASE_URL has a '/' in the password; write it as %2F. "
                      "Edit the password part of DATABASE_URL.")
        else:
            r.fail(C, f"DATABASE_URL has no user:password@ part. Copy it again from {SB_DB}.")
        return None
    # before urlsplit, which reads [...] as an IPv6 address and fails vaguely
    raw_pw = authority.rsplit("@", 1)[0].partition(":")[2]
    if raw_pw.startswith("[") and raw_pw.endswith("]"):
        r.fail(C, "The password in DATABASE_URL is wrapped in [ ]. Those brackets were "
                  "part of the placeholder; remove them.")
        return None

    try:
        p = urlsplit(url)
        host, port = p.hostname or "", p.port
        user, password = unquote(p.username or ""), unquote(p.password or "")
    except ValueError:
        r.fail(C, "DATABASE_URL does not parse (the port is not a number — often a ':' or "
                  "'?' in the password, which must be %3A / %3F).")
        return None

    if not password:
        r.fail(C, "DATABASE_URL has no password.")
        return None
    if password.startswith("[") and password.endswith("]"):
        r.fail(C, "The password in DATABASE_URL is wrapped in [ ]. Those brackets were "
                  "part of the placeholder; remove them.")
        return None
    if host in ("HOST", "") or "xxxx" in host:
        r.fail(C, f"DATABASE_URL still has a placeholder host. Copy it again from {SB_DB}.")
        return None
    if host in ("localhost", "127.0.0.1", "::1"):
        r.warn(C, "DATABASE_URL points at this machine. That's the local database, "
                  "not the one Render should use.")
    elif port == 5432 or port is None:
        hint = ("db.<ref>.supabase.co:5432 is the direct connection: IPv6-only, which "
                "Render cannot reach" if host.startswith("db.") else
                "port 5432 on the pooler is session mode, which holds one connection per "
                "client and runs out quickly")
        r.warn(C, f"DATABASE_URL uses port {port or 5432}. {hint}. "
                  f"Use the transaction pooler on port 6543: {SB_DB}.")
    elif port != 6543:
        r.warn(C, f"DATABASE_URL uses port {port}; Supabase's transaction pooler is 6543.")
    if host.endswith("pooler.supabase.com") and not user.startswith("postgres."):
        r.fail(C, "On the Supabase pooler the user must be postgres.<project-ref>, "
                  f"not {user!r}. Copy the string again from {SB_DB}.")
        return None
    return url, host, port, user


async def check_database(r: Report, url: str):
    parsed = parse_database_url(r, url)
    if not parsed:
        r.fail("schema", "not checked: no database connection")
        return None
    dsn, host, port, user = parsed
    C = "database"
    try:
        # statement_cache_size=0, as app/db.py: the transaction pooler requires it
        conn = await asyncpg.connect(dsn, timeout=15, statement_cache_size=0)
    except asyncpg.InvalidPasswordError:
        r.fail(C, f"password rejected for user {user!r} at {host}. Reset it at Supabase → "
                  "Project Settings → Database → Reset database password, then URL-encode it.")
    except asyncpg.InvalidAuthorizationSpecificationError as e:
        r.fail(C, f"login refused at {host}: {err(e)}")
    except TimeoutError:  # before OSError: since 3.11 it is one
        r.fail(C, f"timed out connecting to {host}:{port}. A direct db.<ref> host is IPv6-only; "
                  f"use the pooler. Otherwise the project may be paused.")
    except (socket.gaierror, OSError) as e:
        if isinstance(e, socket.gaierror) or "getaddrinfo" in str(e):
            r.fail(C, f"host {host!r} not found. Check the host in DATABASE_URL against {SB_DB}.")
        elif "supabase" in host:
            r.fail(C, f"cannot reach {host}:{port}: {err(e)}. Is the Supabase project paused? "
                      "Free projects pause after a week idle (Supabase dashboard → Restore).")
        else:
            r.fail(C, f"cannot reach {host}:{port}: {err(e)}. Is that database running?")
    except Exception as e:  # noqa: BLE001 — anything else: say what, never the DSN
        msg = err(e)
        if "Tenant or user not found" in msg:
            r.fail(C, "the pooler does not know this project/user. The user must be "
                      f"postgres.<project-ref> and the region must match. {SB_DB}.")
        else:
            r.fail(C, f"could not connect to {host}:{port}: {msg}")
    else:
        try:
            v = await conn.fetchval("show server_version")
            r.ok(C, f"connected to {host}:{port} as {user}, PostgreSQL {v}")
            await check_schema(r, conn)
        finally:
            await conn.close()
        return project_ref_from_db(host, user)
    r.fail("schema", "not checked: no database connection")
    return project_ref_from_db(host, user)


async def check_schema(r: Report, conn) -> None:
    C = "schema"
    rels = {row["relname"]: row["relkind"] for row in await conn.fetch(
        """select c.relname, c.relkind::text as relkind from pg_class c
           join pg_namespace n on n.oid = c.relnamespace
           where n.nspname = 'public' and c.relkind in ('r', 'v', 'p')""")}
    cols = {(row["table_name"], row["column_name"]) for row in await conn.fetch(
        "select table_name, column_name from information_schema.columns "
        "where table_schema = 'public'")}

    all_ok = True
    for name, want in MIGRATIONS.items():
        missing = [f"table {t}" for t in want["tables"] if rels.get(t) not in ("r", "p")]
        missing += [f"view {v}" for v in want["views"] if rels.get(v) != "v"]
        missing += [f"{t}.{c}" for t, c in want["columns"] if (t, c) not in cols]
        if missing:
            all_ok = False
            r.fail(C, f"migrations/{name} is not applied (missing: {', '.join(missing)}). "
                      "Run it in Supabase → SQL Editor, after the ones before it.")
    known = set(MIGRATIONS)
    extra = sorted(p.name for p in (ROOT / "migrations").glob("[0-9][0-9][0-9]_*.sql")
                   if p.name not in known)
    if all_ok:
        r.ok(C, f"{', '.join(n.split('_')[0] for n in MIGRATIONS)} applied: all tables, "
                "views and columns present (staff, orders.off_site, ...)")
    if extra:
        r.warn(C, f"no check written for {', '.join(extra)}; add one to MIGRATIONS in "
                  "scripts/check_env.py")


# -------------------------------------------------------- 3, 4, 5: storage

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


# ---------------------------------------------------------------- 6: secrets

def check_app_secrets(r: Report, env: dict) -> None:
    for name, where, min_len in [
        ("APP_PASSWORD", "It is the owner's master password.", 8),
        ("SESSION_SECRET", "It signs sessions and salts every PIN.", 32),
    ]:
        v = env.get(name, "")
        if v in EXAMPLE_DEFAULTS:
            what = "not set" if not v else "still the .env.example default"
            r.fail("secrets", f"{name} is {what}. {where} Choose a real value.")
        elif len(v) < min_len:
            r.warn("secrets", f"{name} is only {len(v)} characters; use at least {min_len}.")
        else:
            r.ok("secrets", f"{name} set ({len(v)} characters), not a default")
    r.line("NOTE", "secrets", "SESSION_SECRET must match what Render has now: changing it "
                              "invalidates every staff PIN (docs/running-it.md).")


# ---------------------------------------------------------------------- main

def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    path = ROOT / ".env"
    if "--env-file" in args:
        i = args.index("--env-file")
        if i + 1 >= len(args):
            print("usage: python scripts/check_env.py [--env-file PATH]")
            return 2
        path = pathlib.Path(args[i + 1])
    if not path.exists():
        print(f"No such file: {path}. Copy .env.example and fill it in.")
        return 2

    env = read_env_file(path)
    db = env.get("DATABASE_URL", "")
    try:
        p = urlsplit(db)
        db_password = p.password or ""
    except ValueError:
        db_password = ""
    # the password as written and decoded, plus anything after the last ':' in
    # the authority, in case the URL is malformed enough that urlsplit misreads it
    authority = db.split("://", 1)[-1].rsplit("@", 1)[0]
    raw_pw = authority.split(":", 1)[1] if ":" in authority else ""
    r = Report([db, db_password, unquote(db_password), raw_pw, unquote(raw_pw),
                env.get("SUPABASE_SERVICE_KEY", ""), env.get("APP_PASSWORD", ""),
                env.get("SESSION_SECRET", "")])

    print(f"Checking {path.name}  (values from the file only; shell variables ignored)\n")
    db_ref = asyncio.run(check_database(r, db))
    check_storage(r, env, db_ref)
    check_app_secrets(r, env)

    print("\nAll checks passed." if not r.failed else
          "\nSomething above will break in production. Fix each FAIL, then run this again.")
    return 1 if r.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
