"""Every photo of one order, for the board's viewer."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from ... import db, storage
from ...auth import OWNER, require

router = APIRouter()


@router.get("/orders/{oid}/photos")
async def order_photos(request: Request, oid: str):
    """Every picture taken for one board row's order: its measurement slip(s),
    newest first, and everything they left with us. Never another order's. Fetched only when tapped, so the board
    never downloads phone-sized photos just to show the list."""
    require(request, *OWNER)
    o = await db.fetchrow("select id, order_no, customer_id from orders where id = $1", oid)
    if not o:
        raise HTTPException(404, "No such order")
    slips = await db.fetch(
        """select photo_key, taken_on, note from measurement_slips
           where order_id = $1 order by taken_on desc, created_at""",
        oid,
    )
    items = await db.fetch(
        """select r.kind, r.returned_at, p.photo_key,
                  row_number() over (partition by r.id order by p.created_at, p.id) as n,
                  count(*) over (partition by r.id) as of
           from received_items r join received_item_photos p on p.item_id = r.id
           where r.order_id = $1 order by r.created_at, r.id, p.created_at, p.id""",
        oid,
    )
    shown = []
    for n, s in enumerate(slips):
        label = f"Measurement slip, {s['taken_on']:%d %b %Y}"
        if n == 0 and any(x["taken_on"] < s["taken_on"] for x in slips):
            label += " (latest)"
        if s["note"]:
            label += f". {s['note']}"
        shown.append({"label": label, "url": await storage.signed_url(s["photo_key"])})
    for r in items:
        label = r["kind"].capitalize() + (f" ({r['n']} of {r['of']})" if r["of"] > 1 else "")
        label += ", given back" if r["returned_at"] else ""
        shown.append({"label": label, "url": await storage.signed_url(r["photo_key"])})
    for n in await db.fetch(
        """select n.body, n.by_name, p.photo_key from order_notes n
           join order_note_photos p on p.note_id = n.id
           where n.order_id = $1 order by n.created_at, p.created_at, p.id""", oid):
        label = f"Photo from {n['by_name']}" + (f". {n['body']}" if n["body"] else "")
        shown.append({"label": label, "url": await storage.signed_url(n["photo_key"])})
    return JSONResponse({"order_no": o["order_no"], "photos": shown})
