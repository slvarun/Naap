"""The cutting master.

Sees: what needs cutting, the measurement slip, who it is assigned to.
Does not see: money, phone numbers, surnames, the customer list.
"""
from datetime import date

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db, storage
from ..auth import OWNER_CUTTER, require
from ..web import templates

router = APIRouter()


@router.get("/cutting", response_class=HTMLResponse)
async def cutting(request: Request):
    who = require(request, *OWNER_CUTTER)
    rows = await db.fetch(
        """
        select * from cutting_queue
        order by is_cut asc, overdue desc, promised_date asc
        """
    )
    slips = {}
    for r in rows:
        if r["is_cut"]:
            continue
        # The slip taken with this order; for a repeat order measured "on
        # file", the customer's latest, marked as from the file.
        latest = await db.fetchrow(
            """select photo_key, taken_on, note, order_id = $2 as own
               from measurement_slips where customer_id = $1
               order by (order_id = $2) is true desc, taken_on desc, created_at desc limit 1""",
            r["customer_id"], r["id"],
        )
        if latest:
            slips[r["id"]] = {
                "url": await storage.signed_url(latest["photo_key"]),
                "taken_on": latest["taken_on"],
                "note": latest["note"],
                "from_file": not latest["own"],
                "stale": (date.today() - latest["taken_on"]).days > 365,
            }
    staff = await db.fetch(
        "select id, name from staff where active and role = 'worker' order by name"
    )
    return templates.TemplateResponse(
        "cutting.html",
        {"request": request, "rows": rows, "slips": slips, "staff": staff,
         "who": who, "uncut": sum(1 for r in rows if not r["is_cut"])},
    )


@router.post("/orders/{oid}/cut")
async def mark_cut(request: Request, oid: str):
    who = require(request, *OWNER_CUTTER)
    await db.execute(
        """update orders set cut_at = now(), cut_by = $2
           where id = $1 and cut_at is null""",
        oid, who["id"],
    )
    return RedirectResponse("/cutting", status_code=303)


@router.post("/orders/{oid}/assign")
async def assign(request: Request, oid: str, assigned_to: str = Form("")):
    require(request, *OWNER_CUTTER)
    sid = assigned_to.strip() or None
    name = None
    if sid:
        name = await db.fetchval("select name from staff where id = $1", sid)
    await db.execute(
        "update orders set assigned_to = $2, with_whom = $3 where id = $1", oid, sid, name
    )
    return RedirectResponse(request.headers.get("referer", "/cutting"), status_code=303)
