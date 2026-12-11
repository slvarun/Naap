"""Notes on an order: a line of text, photos, or both, from the owner or the
cutting master. The photos can instead be filed as a measurement slip taken
for this order (when he measures the customer himself), one slip per photo.

Notes are added, never edited: they are what was said at the time. Workers
do not see them: a note can name the customer, and worker_queue never does.
"""
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse

from ... import db, photos
from ...auth import OWNER_CUTTER, require
from .common import order_page

router = APIRouter()


async def notes_for(oid: str):
    """An order's notes, oldest first, each with its photos ({id, key, url})."""
    rows = await db.fetch(
        "select id, body, by_name, created_at from order_notes where order_id = $1 order by created_at", oid)
    shots = await photos.of_notes([r["id"] for r in rows])
    return [{**dict(r), "photos": shots.get(r["id"], [])} for r in rows]


@router.post("/orders/{oid}/notes")
async def add_note(
    request: Request, oid: str,
    body: str = Form(""), is_slip: str = Form(""),
    photo: list[UploadFile] = File([]),
):
    who = require(request, *OWNER_CUTTER)
    o = await db.fetchrow("select id, customer_id from orders where id = $1", oid)
    if not o:
        raise HTTPException(404, "No such order")
    back = order_page(who, oid)
    body = body.strip()
    chosen = [f for f in photo if f.filename]
    if is_slip and not chosen:
        return RedirectResponse(f"{back}?problem=slip#notes", status_code=303)
    if not body and not chosen:
        return RedirectResponse(f"{back}?problem=empty#notes", status_code=303)

    keys = await photos.upload_all("slips" if is_slip else "notes", chosen)
    if not body and not keys:  # every file was empty
        return RedirectResponse(f"{back}?problem=empty#notes", status_code=303)
    async with db.conn() as c, c.transaction():
        if is_slip:
            for key in keys:
                await c.execute(
                    """insert into measurement_slips (customer_id, order_id, photo_key, source, note, created_at)
                       values ($1, $2, $3, 'customer', nullif($4, ''), clock_timestamp())""",
                    o["customer_id"], oid, key, body)
            # who added it, where the order's notes are read
            what = "a measurement slip" if len(keys) == 1 else f"a measurement slip ({len(keys)} photos)"
            await c.execute(
                "insert into order_notes (order_id, body, by_name) values ($1, $2, $3)",
                oid, f"Added {what}" + (f": {body}" if body else "."), who["name"])
            return RedirectResponse(f"{back}?added=slip#measurements", status_code=303)
        note = await c.fetchval(
            "insert into order_notes (order_id, body, by_name) values ($1, nullif($2, ''), $3) returning id",
            oid, body, who["name"])
        for key in keys:
            await c.execute("insert into order_note_photos (note_id, photo_key) values ($1, $2)", note, key)
    return RedirectResponse(f"{back}?added=note#notes", status_code=303)
