"""Create the local database and apply migrations/NNN_*.sql in order.

    python -m scripts.migrate            # the dev database, from .env or the default
    python -m scripts.migrate --test     # the test database (the tests also do this)

Each file runs once, inside a transaction, and is recorded in
schema_migrations. Local databases only: the live Supabase database is
migrated by hand in the SQL editor, one reviewed file at a time.
"""
import asyncio
import os
import sys

import asyncpg

from scripts.localdb import (DEV_DSN, MIGRATIONS, TEST_DSN, db_name,
                             ensure_database, load_env_file, refuse_unless_local)


async def migrate(dsn: str, quiet: bool = False) -> list[str]:
    refuse_unless_local(dsn, "Migrations here are for local databases.")
    say = (lambda *a: None) if quiet else print

    if await ensure_database(dsn):
        say(f"created database {db_name(dsn)}")

    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            """create table if not exists schema_migrations (
                   filename   text primary key,
                   applied_at timestamptz not null default now())"""
        )
        done = {r["filename"] for r in await conn.fetch("select filename from schema_migrations")}
        if not done and await conn.fetchval("select to_regclass('public.orders') is not null"):
            raise SystemExit(
                f"{db_name(dsn)} already has tables but no record of which migrations "
                "ran. Drop it (docker compose down -v) and run this again."
            )

        applied = []
        for path in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
            if path.name in done:
                continue
            async with conn.transaction():
                await conn.execute(path.read_text(encoding="utf-8"))
                await conn.execute(
                    "insert into schema_migrations (filename) values ($1)", path.name
                )
            applied.append(path.name)
            say(f"applied {path.name}")
        if not applied:
            say(f"{db_name(dsn)} is up to date")
        return applied
    finally:
        await conn.close()


def main() -> None:
    if "--test" in sys.argv:
        dsn = TEST_DSN
    else:
        load_env_file()
        dsn = os.environ.get("DATABASE_URL", DEV_DSN)
    asyncio.run(migrate(dsn))


if __name__ == "__main__":
    main()
