"""Several photos per field: reading them off a form, uploading them, and
reading them back with links.

A measurement slip is one photo per row (two photos of a slip are two
slips). Something they left with us and a note keep their photos in their
own tables (006), so a fabric photographed front and back is still one
thing to give back.
"""
from starlette.datastructures import UploadFile

from . import db, storage

# Slips are listed newest day first, and within a day in the order they were
# saved (taken_on desc, created_at): page 1 of a two-page slip before page 2.

# The phone stops adding at this many in one field (static/photo.js).
MAX_PER_FIELD = 10


def files(form, name: str) -> list[UploadFile]:
    """Every file actually chosen under one field name."""
    return [f for f in form.getlist(name) if isinstance(f, UploadFile) and f.filename]


async def upload_all(prefix: str, chosen: list[UploadFile]) -> list[str]:
    keys = []
    for f in chosen:
        data = await f.read()
        if data:
            keys.append(await storage.upload(prefix, f.filename, data, f.content_type))
    return keys


async def _signed(rows, owner: str) -> dict:
    out: dict = {}
    for r in rows:
        out.setdefault(r[owner], []).append(
            {"id": r["id"], "key": r["photo_key"], "url": await storage.signed_url(r["photo_key"])})
    return out


async def of_items(item_ids) -> dict:
    """{item id: [{id, key, url}, ...]} oldest first; items without photos are absent."""
    if not item_ids:
        return {}
    return await _signed(await db.fetch(
        """select id, item_id, photo_key from received_item_photos
           where item_id = any($1::uuid[]) order by created_at, id""", list(item_ids)), "item_id")


async def of_notes(note_ids) -> dict:
    if not note_ids:
        return {}
    return await _signed(await db.fetch(
        """select id, note_id, photo_key from order_note_photos
           where note_id = any($1::uuid[]) order by created_at, id""", list(note_ids)), "note_id")


async def add_to_item(conn, item_id, keys) -> None:
    for k in keys:
        await conn.execute(
            "insert into received_item_photos (item_id, photo_key) values ($1, $2)", item_id, k)
