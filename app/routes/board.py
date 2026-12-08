"""The owner's live board, and the one entry point that sends each role home."""
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db
from ..auth import ANY_ROLE, require
from ..web import templates

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """One entry point, three destinations."""
    who = require(request, *ANY_ROLE)
    if who["role"] == "cutting_master":
        return RedirectResponse("/cutting", status_code=303)
    if who["role"] == "worker":
        return RedirectResponse("/mine", status_code=303)
    return await board(request, who)


async def board(request: Request, who: dict):
    rows = await db.fetch(
        """
        select * from live_orders
        order by overdue desc, due_soon desc, promised_date asc
        """
    )
    counts = {
        "overdue": sum(1 for r in rows if r["overdue"]),
        "due_soon": sum(1 for r in rows if r["due_soon"]),
        "ready": sum(1 for r in rows if r["status"] == "done"),
    }
    away = await db.fetch("select * from off_site_now")
    return templates.TemplateResponse(
        "board.html",
        {"request": request, "orders": rows, "counts": counts, "away": away,
         "today": date.today(), "who": who},
    )
