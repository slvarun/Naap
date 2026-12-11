"""Editing an order after it was taken: every field, on one page.

Status, payment and "who is making it" also keep their quick controls on the
order page. This page is for putting right anything that was entered wrong
or has changed: the customer, the work, the dates, the money, what they left
with us, and the measurement slip.

Every save that changes something is written to the order's History
(status_log with source='edit', from_status = to_status), so a moved date or
a changed total is never silent. The status trigger is untouched: an edit
cannot change the status, that stays a deliberate tap on the order page.

    edit_input.py  reads and checks the form, uploads the photos
    edit_save.py   makes the changes, in one transaction
"""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ... import db, photos, storage
from ...auth import OWNER, require
from ...web import templates
from ..intake import tailor_names
from . import edit_input, edit_save
from .common import order_for_edit
from .edit_input import FABRIC, PAYMENT, Problem

router = APIRouter()


@router.get("/orders/{oid}/edit", response_class=HTMLResponse)
async def edit_form(request: Request, oid: str, problem: str = ""):
    require(request, *OWNER)
    o = await order_for_edit(oid)
    items = await db.fetch(
        "select * from received_items where order_id = $1 order by created_at", oid
    )
    slips = await db.fetch(
        """select * from measurement_slips where order_id = $1
           order by taken_on desc, created_at""",
        oid,
    )
    urls = {r["id"]: await storage.signed_url(r["photo_key"]) for r in slips}
    return templates.TemplateResponse(
        "edit.html",
        {"request": request, "o": o, "items": items, "slips": slips, "urls": urls,
         "item_photos": await photos.of_items([r["id"] for r in items]),
         "max_photos": photos.MAX_PER_FIELD,
         "tailors": await tailor_names(), "fabric": FABRIC, "payment": PAYMENT,
         "problem": problem},
    )


@router.post("/orders/{oid}/edit")
async def save_edit(request: Request, oid: str):
    require(request, *OWNER)
    o = await order_for_edit(oid)
    try:  # read and check everything before touching anything
        e = await edit_input.read(await request.form(), o)
    except Problem as p:
        return RedirectResponse(f"/orders/{oid}/edit?problem={p.args[0]}", status_code=303)

    items = await db.fetch("select * from received_items where order_id = $1", oid)
    slips = await db.fetch("select id, photo_key from measurement_slips where order_id = $1", oid)
    # this order's item photos only: a ticked id from elsewhere is ignored
    had = await db.fetch(
        """select p.id, p.item_id, p.photo_key from received_item_photos p
           join received_items r on r.id = p.item_id where r.order_id = $1""", oid)

    await edit_input.upload(e, items)
    async with db.conn() as c, c.transaction():
        said, dropped = await edit_save.save(c, oid, o, e, items, slips, had)
    await storage.delete(dropped)  # best effort, after the commit: never a row without its photo
    return RedirectResponse(f"/orders/{oid}?edited={len(said)}", status_code=303)
