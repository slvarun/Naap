"""Helpers shared by the dev scripts and the tests.

The one rule here: nothing in scripts/ or tests/ may write to a database that
is not on this machine. The live shop's data is on Supabase; a test run or a
seed pointed there would mix junk orders into a real business's records.
"""
import os
import pathlib
from urllib.parse import parse_qs, urlsplit, urlunsplit

import asyncpg

ROOT = pathlib.Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "migrations"

# Only for a Postgres on this machine, or the one GitHub Actions starts
# for the tests (.github/workflows/tests.yml). Never Supabase.
DEV_DSN = "postgresql://postgres:postgres@localhost:5432/naap"
TEST_DSN = "postgresql://postgres:postgres@localhost:5432/naap_test"

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def read_env_file(path: pathlib.Path = ROOT / ".env") -> dict[str, str]:
    """KEY=VALUE lines from an env file. Enough for this project; no dependency.

    Quoted values are taken literally. Unquoted values end at ' #' (an inline
    comment), as python-dotenv does, so a '#' inside a password is kept."""
    out = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        out[key.strip()] = value
    return out


def load_env_file(path: pathlib.Path = ROOT / ".env") -> None:
    """Read .env into os.environ, without overriding anything already set."""
    for key, value in read_env_file(path).items():
        os.environ.setdefault(key, value)


def dsn_host(dsn: str) -> str:
    """The host a DSN connects to. A `host=` query parameter wins over the
    netloc, as it does in libpq; no host at all means a local Unix socket."""
    parts = urlsplit(dsn)
    q = parse_qs(parts.query)
    if "host" in q:
        return q["host"][0]
    return parts.hostname or ""


def is_local_dsn(dsn: str) -> bool:
    host = dsn_host(dsn)
    return host == "" or host.startswith("/") or host in _LOCAL_HOSTS


def refuse_unless_local(dsn: str, what: str) -> None:
    if is_local_dsn(dsn) or os.environ.get("I_KNOW_THIS_IS_NOT_LOCAL") == "yes":
        return
    raise SystemExit(
        f"Refusing to run: DATABASE_URL does not look local (host {dsn_host(dsn)!r}).\n"
        f"{what} Never run this against Supabase."
    )


def db_name(dsn: str) -> str:
    return urlsplit(dsn).path.lstrip("/")


def with_db(dsn: str, name: str) -> str:
    p = urlsplit(dsn)
    return urlunsplit((p.scheme, p.netloc, "/" + name, p.query, p.fragment))


async def ensure_database(dsn: str) -> bool:
    """Create the database the DSN names if it does not exist. True if created."""
    name = db_name(dsn)
    admin = await asyncpg.connect(with_db(dsn, "postgres"))
    try:
        exists = await admin.fetchval("select 1 from pg_database where datname = $1", name)
        if exists:
            return False
        # identifiers cannot be bound as parameters; quote it ourselves
        await admin.execute('create database "%s"' % name.replace('"', '""'))
        return True
    finally:
        await admin.close()
