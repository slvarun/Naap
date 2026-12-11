"""Stitching: who is on what, and what is waiting for a tailor.

For the owner and the cutting master. Read from cutting_order (005): no money,
no phone, first name only, for both. Every tailor is listed, free ones too,
so a free tailor and a waiting order can be matched up; nothing is counted
over time or per person.
"""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from .. import db
from ..auth import OWNER_CUTTER, require
from ..web import shop_today, templates

router = APIRouter()


@router.get("/stitching", response_class=HTMLResponse)
async def stitching(request: Request):
    who = require(request, *OWNER_CUTTER)
    today = shop_today()
    rows = await db.fetch(
        """select o.id, o.order_no, o.customer_first_name, o.garments, o.promised_date,
                  o.status, o.assigned_to, o.with_whom, o.alteration_of is not null as is_alteration
           from cutting_order o
           where o.status = 'not_done' and o.cut_at is not null
           order by o.promised_date, o.order_no""")
    work = []
    for r in rows:
        d = dict(r)
        d["days_left"] = (r["promised_date"] - today).days
        d["overdue"] = d["days_left"] < 0
        d["due_soon"] = 0 <= d["days_left"] <= 2
        work.append(d)
    tailors = await db.fetch(
        "select id, name from staff where active and role = 'worker' order by name")
    on = {t["id"]: [] for t in tailors}
    others: dict[str, list] = {}  # given to someone who is no longer a tailor here
    for r in work:
        if r["assigned_to"] in on:
            on[r["assigned_to"]].append(r)
        elif r["assigned_to"]:
            others.setdefault(r["with_whom"] or "Someone", []).append(r)
    people = [(t["name"], on[t["id"]]) for t in tailors] + list(others.items())
    waiting = [r for r in work if not r["assigned_to"]]
    return templates.TemplateResponse(
        "stitching.html",
        {"request": request, "who": who, "people": people, "waiting": waiting,
         "staff": tailors, "page": "/orders/" if who["role"] == "owner" else "/cutting/orders/"},
    )
