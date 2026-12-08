"""What Render health-checks. Deliberately unauthenticated."""
from fastapi import APIRouter

from .. import db, storage

router = APIRouter()


@router.get("/healthz")
async def healthz():
    await db.fetchval("select 1")
    store_ok, store_msg = await storage.check()
    # the database is what Render health-checks on; storage is reported but
    # does not take the service down, since orders still work without photos
    return {"ok": True, "db": "ok", "storage": store_msg}
