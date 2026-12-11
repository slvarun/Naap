"""Quick changes to one order from the counter or the cutting table: status,
who is making it, payment, giving back their things, away from the shop."""
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from ... import db
from ...auth import ANY_ROLE, OWNER, OWNER_CUTTER, require
from .common import order_page

router = APIRouter()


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
            # source <> 'edit': the owner's edits are hers, never stamped as a tailor's
            "update status_log set by_staff = $2 where order_id = $1 and by_staff is null"
            " and source <> 'edit'",
            oid, who["id"],
        )
        return RedirectResponse("/mine", status_code=303)

    # Going back to not_done happens when a garment returns for alteration.
    # It is recorded in the log by the trigger, not hidden.
    await db.execute(
        "update orders set status = $2::order_status where id = $1", oid, status
    )
    if who["role"] != "owner":  # the cutting master: back to his page for it
        return RedirectResponse(order_page(who, oid), status_code=303)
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
