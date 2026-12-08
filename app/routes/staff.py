"""People who work here. Owner only."""
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db
from ..auth import OWNER, hash_pin, require
from ..web import templates

router = APIRouter()


@router.get("/staff", response_class=HTMLResponse)
async def staff_list(request: Request):
    who = require(request, *OWNER)
    rows = await db.fetch(
        """select s.*, (s.pin_hash = 'x') as no_pin,
                  (select count(*) from orders o
                    where o.assigned_to = s.id and o.status = 'not_done') as live
           from staff s where s.active order by s.role, s.name"""
    )
    return templates.TemplateResponse(
        "staff.html", {"request": request, "rows": rows, "who": who}
    )


@router.post("/staff")
async def staff_save(
    request: Request,
    staff_id: str = Form(""), name: str = Form(""),
    role: str = Form("worker"), pin: str = Form(""),
):
    require(request, *OWNER)
    if role not in ("owner", "cutting_master", "worker"):
        raise HTTPException(400, "Unknown role")
    if staff_id:
        if pin.strip():
            await db.execute(
                "update staff set pin_hash = $2 where id = $1", staff_id, hash_pin(pin.strip())
            )
        await db.execute(
            "update staff set role = $2::staff_role where id = $1", staff_id, role
        )
    elif name.strip():
        await db.execute(
            """insert into staff (name, role, pin_hash) values ($1, $2::staff_role, $3)
               on conflict do nothing""",
            name.strip(), role, hash_pin(pin.strip()) if pin.strip() else "x",
        )
    return RedirectResponse("/staff", status_code=303)


@router.post("/staff/{sid}/remove")
async def staff_remove(request: Request, sid: str):
    require(request, *OWNER)
    # deactivated, never deleted: the status log still refers to them
    await db.execute("update staff set active = false where id = $1", sid)
    return RedirectResponse("/staff", status_code=303)
