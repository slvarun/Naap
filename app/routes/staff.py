"""People who work here, and their sign-in links (links.py). Owner only.

Adding someone makes their link at once; the page then offers it ready in
her WhatsApp, and she taps Send. Nothing is sent by the app.
"""
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db, links
from ..auth import LINK_ROLES, OWNER, require
from ..helpers import normalise_phone
from ..web import templates

router = APIRouter()
ROLES = ("owner", "cutting_master", "worker")


@router.get("/staff", response_class=HTMLResponse)
async def staff_list(request: Request, sent: str = "", problem: str = ""):
    who = require(request, *OWNER)
    rows = await db.fetch(
        f"""select s.id, s.name, s.role, s.phone,
                   (select count(*) from orders o
                     where o.assigned_to = s.id and o.status = 'not_done') as live,
                   k.token, k.created_at as link_made, k.used_at, k.device,
                   (k.used_at is null and k.created_at < now() - interval '{links.UNUSED_DAYS} days')
                       as link_expired
              from staff s
              left join lateral (
                   select * from staff_links k where k.staff_id = s.id and k.revoked_at is null
                    order by k.created_at desc limit 1) k on true
             where s.active order by s.role, s.name""")
    people = []
    for r in rows:
        p = dict(r)
        p["link_role"] = r["role"] in LINK_ROLES
        ready = r["token"] and not r["link_expired"]
        p["wa"] = links.whatsapp(request, r["name"], r["phone"], r["token"]) if ready else None
        p["link"] = links.public_url(request, f"/join/{r['token']}") if ready else None
        p["message"] = links.message(request, r["name"], r["token"]) if ready else None
        people.append(p)
    return templates.TemplateResponse(
        "staff.html", {"request": request, "rows": people, "who": who,
                       "sent": sent, "problem": problem})


def _phone(v: str) -> str | None:
    d = normalise_phone(v)
    return d or None


@router.post("/staff")
async def staff_add(request: Request, name: str = Form(""), role: str = Form("worker"),
                    phone: str = Form("")):
    require(request, *OWNER)
    if role not in LINK_ROLES:  # another owner signs in with the shop password: add as staff, then change
        raise HTTPException(400, "Unknown role")
    name = name.strip()
    if not name:
        return RedirectResponse("/staff", status_code=303)
    sid = await db.fetchval(
        """insert into staff (name, role, pin_hash, phone) values ($1, $2::staff_role, 'x', $3)
           on conflict do nothing returning id""", name, role, _phone(phone))
    if not sid:
        return RedirectResponse("/staff?problem=taken", status_code=303)
    await links.issue(str(sid))
    return RedirectResponse(f"/staff?sent={sid}#p-{sid}", status_code=303)


@router.post("/staff/{sid}")
async def staff_save(request: Request, sid: str, role: str = Form(...), phone: str = Form("")):
    require(request, *OWNER)
    if role not in ROLES:
        raise HTTPException(400, "Unknown role")
    await db.execute("update staff set role = $2::staff_role, phone = $3 where id = $1",
                     sid, role, _phone(phone))
    # an owner signs in with the shop password, never a link
    if role not in LINK_ROLES:
        await links.turn_off(sid)
    return RedirectResponse(f"/staff#p-{sid}", status_code=303)


@router.post("/staff/{sid}/link")
async def new_link(request: Request, sid: str):
    """A new link; the old one, and the phone using it, stop working."""
    require(request, *OWNER)
    ok = await db.fetchval(
        "select true from staff where id = $1 and active and role::text = any($2::text[])",
        sid, list(LINK_ROLES))
    if not ok:
        raise HTTPException(404, "No such person")
    await links.issue(sid)
    return RedirectResponse(f"/staff?sent={sid}#p-{sid}", status_code=303)


@router.post("/staff/{sid}/link/off")
async def link_off(request: Request, sid: str):
    require(request, *OWNER)
    await links.turn_off(sid)
    return RedirectResponse(f"/staff#p-{sid}", status_code=303)


@router.post("/staff/{sid}/remove")
async def staff_remove(request: Request, sid: str):
    require(request, *OWNER)
    # deactivated, never deleted: the status log still refers to them
    await db.execute("update staff set active = false where id = $1", sid)
    await links.turn_off(sid)
    return RedirectResponse("/staff", status_code=303)
