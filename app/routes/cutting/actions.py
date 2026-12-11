"""What the cutting master does to an order from his list: mark it cut, and
give it to a tailor. Each goes back to the page it was done from."""
from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ... import db
from ...auth import OWNER_CUTTER, require

router = APIRouter()


@router.post("/orders/{oid}/cut")
async def mark_cut(request: Request, oid: str):
    who = require(request, *OWNER_CUTTER)
    await db.execute(
        """update orders set cut_at = now(), cut_by = $2
           where id = $1 and cut_at is null""",
        oid, who["id"],
    )
    return RedirectResponse(request.headers.get("referer", "/cutting"), status_code=303)


@router.post("/orders/{oid}/assign")
async def assign(request: Request, oid: str, assigned_to: str = Form("")):
    """Give it to a tailor. Only once it is cut: a tailor can't start on cloth
    that isn't cut yet. Taking the tailor off is always allowed."""
    require(request, *OWNER_CUTTER)
    sid = assigned_to.strip() or None
    name = None
    if sid:
        name = await db.fetchval("select name from staff where id = $1", sid)
    # checked in the update itself, so a page left open from before can't skip it
    done = await db.fetchval(
        """update orders set assigned_to = $2, with_whom = $3
           where id = $1 and ($2::uuid is null or cut_at is not null) returning id""",
        oid, sid, name,
    )
    if not done:
        return RedirectResponse(f"/cutting/orders/{oid}?problem=cut_first#stitch", status_code=303)
    return RedirectResponse(request.headers.get("referer", "/cutting"), status_code=303)
