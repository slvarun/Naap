"""The customer list: search, one customer's history, their measurement slips."""
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db, storage
from ..auth import OWNER, require
from ..helpers import stale
from ..web import templates

router = APIRouter()


@router.get("/customers", response_class=HTMLResponse)
async def customer_search(request: Request, q: str = ""):
    require(request, *OWNER)
    rows = []
    if q.strip():
        rows = await db.fetch(
            """
            select c.*, (select count(*) from orders o where o.customer_id = c.id) as orders
            from customers c
            where c.phone like '%' || $1 || '%' or lower(c.name) like '%' || lower($1) || '%'
            order by c.name limit 25
            """,
            q.strip(),
        )
    return templates.TemplateResponse(
        "customers.html", {"request": request, "rows": rows, "q": q}
    )


@router.get("/customers/{cid}", response_class=HTMLResponse)
async def customer_detail(request: Request, cid: str):
    require(request, *OWNER)
    c = await db.fetchrow("select * from customers where id = $1", cid)
    if not c:
        raise HTTPException(404, "No such customer")
    slips = await db.fetch(
        "select * from measurement_slips where customer_id = $1 order by taken_on desc", cid
    )
    orders = await db.fetch(
        "select * from orders where customer_id = $1 order by created_at desc limit 20", cid
    )
    urls = {r["id"]: await storage.signed_url(r["photo_key"]) for r in slips}
    return templates.TemplateResponse(
        "customer.html",
        {"request": request, "c": c, "slips": slips, "orders": orders,
         "urls": urls, "stale_measurement": stale(slips)},
    )


@router.post("/customers/{cid}/slip")
async def add_slip(
    request: Request, cid: str,
    slip: UploadFile = File(...),
    source: str = Form("customer"),
    note: str = Form(""),
):
    require(request, *OWNER)
    data = await slip.read()
    if data:
        key = await storage.upload("slips", slip.filename, data, slip.content_type)
        # A new slip never overwrites an old one. Both are kept, both dated.
        await db.execute(
            """insert into measurement_slips (customer_id, photo_key, source, note)
               values ($1, $2, $3::measurement_source, nullif($4,''))""",
            cid, key, source, note.strip(),
        )
    return RedirectResponse(f"/customers/{cid}", status_code=303)
