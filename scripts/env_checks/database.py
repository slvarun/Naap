"""Checks 1 and 2: DATABASE_URL reaches the right database, and every
migration has been applied to it."""
import socket
from urllib.parse import unquote, urlsplit

import asyncpg

from .report import ROOT, SB_DB, Report, err, project_ref_from_db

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
    "005_cutting_order_and_notes.sql": {
        "tables": ["order_notes"],
        "views": ["cutting_order"],
        "columns": [],
    },
    "006_many_photos.sql": {
        "tables": ["received_item_photos", "order_note_photos"],
        "views": [],
        "columns": [],
    },
    "007_alterations.sql": {
        "tables": [],
        "views": [],
        "columns": [("orders", "alteration_of"), ("worker_queue", "is_alteration"),
                    ("cutting_order", "alteration_of")],
    },
    "008_sign_in_links.sql": {
        "tables": ["staff_links"],
        "views": [],
        "columns": [("staff", "phone")],
    },
}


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
