"""Money owed, oldest first."""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from .. import db
from ..auth import OWNER, require
from ..web import templates

router = APIRouter()


@router.get("/outstanding", response_class=HTMLResponse)
async def outstanding(request: Request):
    require(request, *OWNER)
    rows = await db.fetch("select * from outstanding")
    total = sum(r["amount_due"] for r in rows) if rows else 0
    return templates.TemplateResponse(
        "outstanding.html", {"request": request, "rows": rows, "total": total}
    )
