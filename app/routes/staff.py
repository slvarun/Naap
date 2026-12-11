"""People who work here. Owner only."""
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db
from ..auth import OWNER, hash_pin, pin_ok, require
from ..web import templates
from .login import unlock

router = APIRouter()


@router.get("/staff", response_class=HTMLResponse)
async def staff_list(request: Request, problem: str = ""):
    who = require(request, *OWNER)
    rows = await db.fetch(
        """select s.*, (s.pin_hash = 'x') as no_pin,
                  (select count(*) from orders o
                    where o.assigned_to = s.id and o.status = 'not_done') as live
           from staff s where s.active order by s.role, s.name"""
    )
    return templates.TemplateResponse(
        "staff.html", {"request": request, "rows": rows, "who": who, "problem": problem}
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
    pin = pin.strip()
    if pin and not pin_ok(pin):
        return RedirectResponse("/staff?problem=pin", status_code=303)
    if staff_id:
        if pin:
            # a new PIN ends their sessions on every phone (see auth.fingerprint)
            who = await db.fetchval(
                "update staff set pin_hash = $2 where id = $1 returning name", staff_id, hash_pin(pin))
            if who:  # and lifts a lockout from wrong tries, as the sign-in page promises
                unlock("staff:" + who.lower())
        await db.execute(
            "update staff set role = $2::staff_role where id = $1", staff_id, role
        )
    elif name.strip():
        await db.execute(
            """insert into staff (name, role, pin_hash) values ($1, $2::staff_role, $3)
               on conflict do nothing""",
            name.strip(), role, hash_pin(pin) if pin else "x",
        )
    return RedirectResponse("/staff", status_code=303)


@router.post("/staff/{sid}/remove")
async def staff_remove(request: Request, sid: str):
    require(request, *OWNER)
    # deactivated, never deleted: the status log still refers to them
    await db.execute("update staff set active = false where id = $1", sid)
    return RedirectResponse("/staff", status_code=303)
