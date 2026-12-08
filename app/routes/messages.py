"""The message she sends.

Composed here, sent by her. Never automatic: a wrong balance in a
customer's hand is worse than a message sent a minute later.
"""
import urllib.parse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, db
from ..auth import OWNER, require
from ..helpers import wa_number
from ..web import templates
from .orders import order_with_customer

router = APIRouter()


def ready_text(o) -> str:
    lines = [f"Your {o['garments']} are ready for collection.",
             f"We're open until {config.CLOSING} today."]
    if o["balance"] and o["balance"] > 0:
        lines.append(f"Balance due is ₹{o['balance']:,.0f}.")
    return "\n\n".join(lines)


@router.get("/orders/{oid}/message", response_class=HTMLResponse)
async def ready_message(request: Request, oid: str):
    require(request, *OWNER)
    o = await order_with_customer(oid)
    if not o:
        raise HTTPException(404, "No such order")

    text = ready_text(o)
    wa = "https://wa.me/" + wa_number(o["customer_phone"]) + "?text=" + urllib.parse.quote(text)
    return templates.TemplateResponse(
        "message.html",
        {"request": request, "o": o, "text": text, "wa": wa,
         "already_sent": o["ready_notified_at"]},
    )


@router.post("/orders/{oid}/message/sent")
async def mark_message_sent(request: Request, oid: str):
    require(request, *OWNER)
    await db.execute(
        "update orders set ready_notified_at = now() where id = $1 and ready_notified_at is null",
        oid,
    )
    return RedirectResponse(f"/orders/{oid}", status_code=303)
