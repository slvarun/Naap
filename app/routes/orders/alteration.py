"""A garment that came back for an alteration.

It becomes a new order for the same customer, linked to the old one
(orders.alteration_of, 007), with its own date and its own money. The old
order, its slips, payments and history stay exactly as they were: old orders
are never reopened or rewritten.

Whether it goes through the cutting master is chosen each time. Most
alterations need no cutting: then it is marked cut at once and goes straight
to the tailors' queue (or the cutting master can give it to someone).
"""
import uuid
from datetime import timedelta

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from ... import db, photos, storage
from ...auth import OWNER, require
from ...helpers import as_date, money
from ...web import shop_today, templates

router = APIRouter()

DAYS_TO_ALTER = 3  # the form's starting "ready by"; she changes it as she likes


def _token(v: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(v.strip())
    except (ValueError, AttributeError):
        return None


async def _old(oid: str):
    o = await db.fetchrow(
        """select o.id, o.order_no, o.customer_id, o.garments, o.status, c.name as customer_name
           from orders o join customers c on c.id = o.customer_id where o.id = $1""",
        oid,
    )
    if not o:
        raise HTTPException(404, "No such order")
    return o


@router.get("/orders/{oid}/alteration", response_class=HTMLResponse)
async def alteration_form(request: Request, oid: str):
    require(request, *OWNER)
    o = await _old(oid)
    if o["status"] == "not_done":  # still being made: change it, don't start another
        return RedirectResponse(f"/orders/{oid}", status_code=303)
    return templates.TemplateResponse(
        "alteration.html",
        {"request": request, "o": o, "token": uuid.uuid4(),
         "ready_by": shop_today() + timedelta(days=DAYS_TO_ALTER)},
    )


@router.post("/orders/{oid}/alteration")
async def alteration_save(
    request: Request,
    oid: str,
    garments: str = Form(...),
    promised_date: str = Form(...),
    total_amount: str = Form(""),
    advance_paid: str = Form("0"),
    needs_cutting: str = Form(""),
    intake_token: str = Form(""),
    brought_back: list[UploadFile] = File([]),
):
    require(request, *OWNER)
    old = await _old(oid)
    if old["status"] == "not_done":
        return RedirectResponse(f"/orders/{oid}", status_code=303)
    token = _token(intake_token)
    if token and (done := await db.fetchval("select id from orders where intake_token = $1", token)):
        return RedirectResponse(f"/orders/{done}", status_code=303)

    keys = await photos.upload_all("received", [f for f in brought_back if f.filename])
    done = None
    async with db.conn() as c, c.transaction():
        if token:  # repeated taps on Save make one order (as at intake)
            await c.execute("select pg_advisory_xact_lock(hashtext($1))", str(token))
            done = await c.fetchval("select id from orders where intake_token = $1", token)
        if not done:
            new = await c.fetchval(
                """insert into orders (order_no, customer_id, garments, fabric, promised_date,
                                       advance_paid, total_amount, intake_token, alteration_of,
                                       cut_at)
                   values (next_order_no(), $1, $2, 'customer', $3, $4, $5, $6, $7,
                           case when $8 then null else now() end)
                   returning id""",
                old["customer_id"], garments.strip() or f"Alteration of {old['order_no']}",
                as_date(promised_date), money(advance_paid),
                money(total_amount) if total_amount.strip() else None,
                token, old["id"], bool(needs_cutting),
            )
            # The garment itself is theirs and goes back to them: kept with
            # the new order, like anything handed over at the counter.
            item = await c.fetchval(
                "insert into received_items (order_id, kind) values ($1, $2) returning id",
                new, f"Brought back from {old['order_no']}")
            await photos.add_to_item(c, item, keys)
            await c.execute(
                """insert into status_log (order_id, from_status, to_status, source, note)
                   values ($1, null, 'not_done', 'alteration', $2)""",
                new, old["order_no"])
    if done:  # the other tap won: its photos are the ones kept
        await storage.delete(keys)
        new = done
    return RedirectResponse(f"/orders/{new}", status_code=303)
