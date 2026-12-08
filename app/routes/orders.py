"""One order: the detail page, and every change that can be made to it
from the counter (status, tailor, payment, returning the customer's things)."""
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db, storage
from ..auth import ANY_ROLE, OWNER, OWNER_CUTTER, require
from ..helpers import stale
from ..web import templates
from .intake import tailor_names

router = APIRouter()


async def order_with_customer(oid: str):
    """The order plus who it is for and what is still owed. Owner screens only."""
    return await db.fetchrow(
        """
        select o.*, c.name as customer_name, c.phone as customer_phone,
               coalesce(o.total_amount,0) - o.advance_paid as balance
        from orders o join customers c on c.id = o.customer_id
        where o.id = $1
        """,
        oid,
    )


@router.get("/orders/{oid}", response_class=HTMLResponse)
async def order_detail(request: Request, oid: str):
    require(request, *OWNER)
    o = await order_with_customer(oid)
    if not o:
        raise HTTPException(404, "No such order")

    items = await db.fetch("select * from received_items where order_id = $1 order by created_at", oid)
    slips = await db.fetch(
        """select * from measurement_slips where customer_id = $1
           order by taken_on desc limit 5""",
        o["customer_id"],
    )
    log = await db.fetch("select * from status_log where order_id = $1 order by at desc", oid)

    item_urls = {r["id"]: await storage.signed_url(r["photo_key"]) for r in items}
    slip_urls = {r["id"]: await storage.signed_url(r["photo_key"]) for r in slips}

    pending_returns = [r for r in items if r["to_return"] and r["returned_at"] is None]

    return templates.TemplateResponse(
        "order.html",
        {
            "request": request, "o": o, "items": items, "slips": slips, "log": log,
            "item_urls": item_urls, "slip_urls": slip_urls,
            "tailors": await tailor_names(),
            "pending_returns": pending_returns,
            "stale_measurement": stale(slips),
        },
    )


@router.post("/orders/{oid}/status")
async def set_status(request: Request, oid: str, status: str = Form(...)):
    who = require(request, *ANY_ROLE)
    if status not in ("not_done", "done", "collected"):
        raise HTTPException(400, "Unknown status")

    if who["role"] == "worker":
        # only their own work, and never "collected" — that is a counter
        # action, tied to money and to handing back the customer's things.
        if status == "collected":
            raise HTTPException(status_code=303, headers={"Location": "/mine"})
        owns = await db.fetchval(
            "select 1 from orders where id = $1 and assigned_to = $2", oid, who["id"]
        )
        if not owns:
            raise HTTPException(status_code=303, headers={"Location": "/mine"})
        await db.execute(
            "update orders set status = $2::order_status where id = $1", oid, status
        )
        await db.execute(
            "update status_log set by_staff = $2 where order_id = $1 and by_staff is null",
            oid, who["id"],
        )
        return RedirectResponse("/mine", status_code=303)

    # Going back to not_done happens when a garment returns for alteration.
    # It is recorded in the log by the trigger, not hidden.
    await db.execute(
        "update orders set status = $2::order_status where id = $1", oid, status
    )
    if status == "done":
        return RedirectResponse(f"/orders/{oid}/message", status_code=303)
    return RedirectResponse(f"/orders/{oid}", status_code=303)


@router.post("/orders/{oid}/with")
async def set_tailor(request: Request, oid: str, with_whom: str = Form("")):
    require(request, *OWNER_CUTTER)
    await db.execute(
        "update orders set with_whom = nullif($2,'') where id = $1", oid, with_whom.strip()
    )
    return RedirectResponse(f"/orders/{oid}", status_code=303)


@router.post("/orders/{oid}/payment")
async def set_payment(
    request: Request, oid: str,
    payment: str = Form(...), total_amount: str = Form(""), advance_paid: str = Form(""),
):
    require(request, *OWNER)
    if payment not in ("unpaid", "part_paid", "settled"):
        raise HTTPException(400, "Unknown payment state")
    await db.execute(
        """
        update orders set payment = $2::payment_state,
               total_amount = coalesce(nullif($3,'')::numeric, total_amount),
               advance_paid = coalesce(nullif($4,'')::numeric, advance_paid)
        where id = $1
        """,
        oid, payment, total_amount.strip(), advance_paid.strip(),
    )
    return RedirectResponse(f"/orders/{oid}", status_code=303)


@router.post("/orders/{oid}/return/{item_id}")
async def mark_returned(request: Request, oid: str, item_id: str):
    require(request, *OWNER)
    await db.execute(
        "update received_items set returned_at = now() where id = $1 and order_id = $2",
        item_id, oid,
    )
    return RedirectResponse(f"/orders/{oid}", status_code=303)


@router.post("/orders/{oid}/offsite")
async def toggle_offsite(request: Request, oid: str, off: str = Form("1")):
    require(request, *OWNER_CUTTER)
    going_out = off == "1"
    await db.execute(
        """update orders
              set off_site = $2,
                  off_site_since = case when $2 then coalesce(off_site_since, now()) else null end
            where id = $1""",
        oid, going_out,
    )
    return RedirectResponse(request.headers.get("referer", "/cutting"), status_code=303)
