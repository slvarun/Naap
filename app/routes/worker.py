"""A worker's own screen.

Sees only their own assigned work: the garment and the date.
No customer, no phone, no money — worker_queue does not even select them.
If a tailor leaves, the customer list does not leave with them.
"""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from .. import db
from ..auth import ANY_ROLE, require
from ..web import templates

router = APIRouter()


@router.get("/mine", response_class=HTMLResponse)
async def my_work(request: Request):
    who = require(request, *ANY_ROLE)
    if not who["id"]:
        return templates.TemplateResponse(
            "worker.html", {"request": request, "rows": [], "who": who, "noid": True}
        )
    rows = await db.fetch(
        """
        select * from worker_queue where assigned_to = $1
        order by overdue desc, promised_date asc
        """,
        who["id"],
    )
    return templates.TemplateResponse(
        "worker.html", {"request": request, "rows": rows, "who": who, "noid": False}
    )
