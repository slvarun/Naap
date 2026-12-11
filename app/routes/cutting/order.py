"""One order for the cutting master: everything about it except money.
Built on the cutting_order view (005): no money, no phone, first name only.
Its History leaves out the owner's edit entries, which name money and phones."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from ... import db, photos, storage
from ...auth import OWNER_CUTTER, require
from ...web import shop_today, templates
from ..orders import notes_for

router = APIRouter()


FABRIC = {"customer": "Theirs", "shop": "Ours", "both": "Some theirs, some ours"}


@router.get("/cutting/orders/{oid}", response_class=HTMLResponse)
async def cutting_order(request: Request, oid: str, problem: str = "", added: str = ""):
    """One order, everything about it except money. Built on cutting_order,
    which has no money, no phone and only the first name."""
    who = require(request, *OWNER_CUTTER)
    o = await db.fetchrow("select * from cutting_order where id = $1", oid)
    if not o:
        raise HTTPException(404, "No such order")
    # The view counts days from the database's date, which is UTC: a day
    # behind India until 5:30 am. Count from the shop's day, as his list does.
    o = dict(o)
    o["days_left"] = (o["promised_date"] - shop_today()).days
    o["overdue"] = o["days_left"] < 0 and o["status"] == "not_done"
    items = await db.fetch(
        """select id, kind, to_return, returned_at from received_items
           where order_id = $1 order by created_at""", oid)
    slips = await db.fetch(
        """select id, photo_key, taken_on, note, source from measurement_slips
           where order_id = $1 order by taken_on desc, created_at""", oid)
    # No slip with this order: he cuts from the file, so show the latest,
    # labelled as from the file (as the cutting list does).
    on_file = None if slips else await db.fetchrow(
        """select s.id, s.photo_key, s.taken_on, s.note, s.source, o.order_no
           from measurement_slips s left join orders o on o.id = s.order_id
           where s.customer_id = $1 order by s.taken_on desc, s.created_at desc limit 1""",
        o["customer_id"])
    urls = {r["id"]: await storage.signed_url(r["photo_key"])
            for r in [*slips, *([on_file] if on_file else [])] if r["photo_key"]}
    # Status changes only: the owner's edit entries can name money and phones.
    log = await db.fetch(
        """select l.at, l.from_status, l.to_status, l.with_whom, l.source, l.note from status_log l
           where l.order_id = $1 and l.source <> 'edit' order by l.at desc""", oid)
    altered_from = o["alteration_of"] and await db.fetchrow(
        "select id, order_no from cutting_order where id = $1", o["alteration_of"])
    alterations = await db.fetch(
        """select id, order_no, status, promised_date from cutting_order
           where alteration_of = $1 order by created_at""", oid)
    staff = await db.fetch("select id, name from staff where active and role = 'worker' order by name")
    newest = slips[0] if slips else on_file
    return templates.TemplateResponse(
        "cutting_order.html",
        {"request": request, "who": who, "o": o, "items": items, "slips": slips,
         "item_photos": await photos.of_items([r["id"] for r in items]),
         "on_file": on_file, "urls": urls, "log": log, "staff": staff,
         "notes": await notes_for(oid), "fabric": FABRIC[o["fabric"]],
         "stale_measurement": bool(newest) and (shop_today() - newest["taken_on"]).days > 365,
         "problem": problem, "added": added,
         "altered_from": altered_from, "alterations": alterations},
    )
