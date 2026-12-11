"""The owner's page for one order: everything about it, money included."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from ... import db, photos, storage
from ...auth import OWNER, require
from ...helpers import stale
from ...web import shop_today, templates
from ..intake import tailor_names
from .common import order_with_customer
from .notes import notes_for

router = APIRouter()


@router.get("/orders/{oid}", response_class=HTMLResponse)
async def order_detail(request: Request, oid: str, edited: int | None = None,
                       problem: str = "", added: str = ""):
    require(request, *OWNER)
    o = await order_with_customer(oid)
    if not o:
        raise HTTPException(404, "No such order")

    items = await db.fetch("select * from received_items where order_id = $1 order by created_at", oid)
    # Only the slips taken with this order (see 004). When it has none, the
    # latest on the customer's file is named, not shown as if it were this order's.
    slips = await db.fetch(
        """select * from measurement_slips where order_id = $1
           order by taken_on desc, created_at""",
        oid,
    )
    on_file = None if slips else await db.fetchrow(
        """select s.taken_on, o.order_no from measurement_slips s
           left join orders o on o.id = s.order_id
           where s.customer_id = $1 order by s.taken_on desc, s.created_at desc limit 1""",
        o["customer_id"],
    )
    log = await db.fetch("select * from status_log where order_id = $1 order by at desc", oid)
    # Linked both ways: what this came back from, and what came back from it.
    altered_from = o["alteration_of"] and await db.fetchrow(
        "select id, order_no from orders where id = $1", o["alteration_of"])
    alterations = await db.fetch(
        """select id, order_no, status, promised_date from orders
           where alteration_of = $1 order by created_at""", oid)

    item_photos = await photos.of_items([r["id"] for r in items])
    slip_urls = {r["id"]: await storage.signed_url(r["photo_key"]) for r in slips}

    pending_returns = [r for r in items if r["to_return"] and r["returned_at"] is None]

    return templates.TemplateResponse(
        "order.html",
        {
            "request": request, "o": o, "items": items, "slips": slips, "log": log,
            "item_photos": item_photos, "slip_urls": slip_urls,
            "tailors": await tailor_names(),
            "pending_returns": pending_returns,
            "on_file": on_file,
            "stale_measurement": stale(slips or ([on_file] if on_file else [])),
            # Computed here, never stored: how far past or before the promise.
            "days_left": (o["promised_date"] - shop_today()).days,
            "edited": edited,
            "notes": await notes_for(oid), "problem": problem, "added": added,
            "altered_from": altered_from, "alterations": alterations,
        },
    )
