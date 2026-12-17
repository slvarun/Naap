"""Postgres access. One pool, plain SQL, no ORM.

At 120 live orders there is nothing to optimise and nothing to abstract.
"""
import asyncio
import os
from contextlib import asynccontextmanager

import asyncpg

_pool: asyncpg.Pool | None = None


async def connect() -> None:
    global _pool
    dsn = os.environ["DATABASE_URL"]
    # statement_cache_size=0 is required behind Supabase's transaction pooler.
    _pool = await asyncpg.create_pool(
        dsn, min_size=1, max_size=5, statement_cache_size=0
    )


async def disconnect() -> None:
    """Close the pool, but never wait long: a polite close can hang behind
    Supabase's pooler, and then a restart or a --reload never finishes."""
    if _pool is not None:
        try:
            await asyncio.wait_for(_pool.close(), timeout=5)
        except asyncio.TimeoutError:
            _pool.terminate()


@asynccontextmanager
async def conn():
    assert _pool is not None, "connect() was not called"
    async with _pool.acquire() as c:
        yield c


async def fetch(q: str, *args):
    async with conn() as c:
        return await c.fetch(q, *args)


async def fetchrow(q: str, *args):
    async with conn() as c:
        return await c.fetchrow(q, *args)


async def fetchval(q: str, *args):
    async with conn() as c:
        return await c.fetchval(q, *args)


async def execute(q: str, *args):
    async with conn() as c:
        return await c.execute(q, *args)
