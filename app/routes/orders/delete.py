"""Deleting an order taken by mistake or twice.

It cannot be undone: the order, its History, its notes and what was recorded
as left with us (and those photos) go. The customer and their measurement
slips stay: they belong to the customer. When money was paid or their things
are still here, she types the order number, so a stray tap can never lose a
record of someone's cloth.
"""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ... import db, storage
from ...auth import OWNER, require
from ...web import templates
from .common import order_for_edit

router = APIRouter()


async def _at_stake(oid: str):
    o = await order_for_edit(oid)
    with_us = await db.fetch(
        """select kind from received_items where order_id = $1
           and to_return and returned_at is null order by created_at""", oid)
    n_items = await db.fetchval("select count(*) from received_items where order_id = $1", oid)
    must_type = o["advance_paid"] > 0 or bool(with_us)
    return o, with_us, n_items, must_type


@router.get("/orders/{oid}/delete", response_class=HTMLResponse)
async def delete_form(request: Request, oid: str, wrong: int = 0):
    require(request, *OWNER)
    o, with_us, n_items, must_type = await _at_stake(oid)
    return templates.TemplateResponse(
        "delete.html",
        {"request": request, "o": o, "with_us": with_us, "n_items": n_items,
         "must_type": must_type, "wrong": wrong},
    )


@router.post("/orders/{oid}/delete")
async def delete_order(request: Request, oid: str):
    require(request, *OWNER)
    o, with_us, n_items, must_type = await _at_stake(oid)
    form = await request.form()
    typed = str(form.get("confirm_no") or "").strip().upper().replace(" ", "")
    if must_type and typed != o["order_no"].upper():
        return RedirectResponse(f"/orders/{oid}/delete?wrong=1", status_code=303)
    keys = [r["photo_key"] for r in await db.fetch(
        """select p.photo_key from received_item_photos p
             join received_items r on r.id = p.item_id where r.order_id = $1
           union all
           select p.photo_key from order_note_photos p
             join order_notes n on n.id = p.note_id where n.order_id = $1""", oid)]
    # received_items, order_notes and status_log go with it (on delete cascade)
    await db.execute("delete from orders where id = $1", oid)
    await storage.delete(keys)
    return RedirectResponse(f"/?deleted={o['order_no']}", status_code=303)
