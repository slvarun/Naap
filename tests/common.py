"""Shared setup for the test suites. Real Postgres, no mocks for the database.

Call prepare() before importing the app: it fixes the environment the app
reads at import time, refuses to touch a database that is not local, and
rebuilds the test database from scratch so every run starts identical.
"""
import asyncio
import os
import sys
from urllib.parse import urlsplit

import asyncpg

from scripts.localdb import TEST_DSN, db_name, refuse_unless_local
from scripts.migrate import migrate

_TABLES = "order_notes, status_log, received_items, measurement_slips, orders, customers, staff"


def prepare(app_password: str, session_secret: str, fixture=None) -> str:
    """Set the env, guard, migrate and empty the test database, then run
    `fixture(conn)` (an async callable) to put known rows in. Returns the DSN."""
    os.environ.setdefault("DATABASE_URL", TEST_DSN)
    os.environ["APP_PASSWORD"] = app_password
    os.environ["SESSION_SECRET"] = session_secret
    os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
    os.environ.setdefault("SUPABASE_SERVICE_KEY", "dummy")
    dsn = os.environ["DATABASE_URL"]

    # Tests create and modify orders. Refuse to run against anything that is
    # not a local database — pointing this at Supabase would write junk into
    # real data.
    refuse_unless_local(dsn, "These tests write orders.")
    # And they empty every table first, so never a local database that holds
    # anything worth keeping either.
    if not db_name(dsn).endswith("_test"):
        raise SystemExit(
            f"Refusing to run: the tests wipe the database, and {db_name(dsn)!r} "
            "is not named *_test.\nUnset DATABASE_URL to use the default "
            f"({urlsplit(TEST_DSN).path.lstrip('/')} on localhost:5432)."
        )

    asyncio.run(_reset(dsn, fixture))
    return dsn


async def _reset(dsn: str, fixture) -> None:
    await migrate(dsn, quiet=True)
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(f"truncate {_TABLES} restart identity cascade")
        await conn.execute("alter sequence order_no_seq restart with 1")
        if fixture:
            await fixture(conn)
    finally:
        await conn.close()


def query(sql: str, *args):
    """One value from the test database, outside the app."""
    async def run():
        c = await asyncpg.connect(os.environ["DATABASE_URL"])
        try:
            return await c.fetchval(sql, *args)
        finally:
            await c.close()
    return asyncio.run(run())


def query_all(sql: str, *args):
    """Every row, as asyncpg Records, from the test database."""
    async def run():
        c = await asyncpg.connect(os.environ["DATABASE_URL"])
        try:
            return await c.fetch(sql, *args)
        finally:
            await c.close()
    return asyncio.run(run())


class Checks:
    def __init__(self):
        self.ok = self.fail = 0
        # the Windows console defaults to cp1252 and mangles "—" and "→"
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")

    def __call__(self, label, cond, detail=""):
        if cond:
            self.ok += 1
            print(f"  PASS  {label}")
        else:
            self.fail += 1
            print(f"  FAIL  {label} {detail}")

    def finish(self):
        print(f"\n{self.ok} passed, {self.fail} failed")
        raise SystemExit(1 if self.fail else 0)


def new_link(name: str) -> str:
    """A fresh sign-in link for this person, made as the People page makes
    one (any older link of theirs is turned off). Returns the token."""
    import secrets
    from app.links import token_hash
    token = secrets.token_urlsafe(24)
    query("""update staff_links set revoked_at = now()
              where staff_id = (select id from staff where lower(name) = lower($1) and active)
                and revoked_at is null""", name)
    query("""insert into staff_links (staff_id, token_hash, token)
             select id, $2, $3 from staff where lower(name) = lower($1) and active""",
          name, token_hash(token), token)
    return token


def sign_in(c, name: str, password: str = ""):
    """The owner with the shop password (name ""), or a person by opening a
    new link of theirs and tapping "Open on this phone"."""
    if not name:
        return c.post("/login", data={"password": password}, follow_redirects=False)
    return c.post(f"/join/{new_link(name)}", follow_redirects=False)
