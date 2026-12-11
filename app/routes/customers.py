"""The customer list: search, one customer's history, their measurement slips."""
import re

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import db, photos, storage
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


def _like(text: str) -> str:
    """Escape LIKE wildcards so a typed % or _ matches only itself."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def phone_digits(typed: str) -> str:
    """What she has typed of a number so far, as the digits we store.
    '+91 98480' and '098480' both become '98480'."""
    t = typed.strip()
    d = re.sub(r"\D", "", t)
    if t.startswith("+91") or (len(d) > 10 and d.startswith("91")):
        d = d[2:]
    return d.lstrip("0")


# Declared before /customers/{cid}, or "suggest" would be read as an id.
@router.get("/customers/suggest")
async def customer_suggest(request: Request, phone: str = "", name: str = ""):
    """Customers matching what is typed on the new-order form so far.
    A phone number is not unique (a mother and daughter often share one),
    so a full number can return several people: she picks, or adds a new one."""
    require(request, *OWNER)
    digits, name = phone_digits(phone), name.strip().lower()
    by_phone, by_name = len(digits) >= 3, len(name) >= 2
    if not (by_phone or by_name):
        return JSONResponse({"customers": []})
    conds, args = [], []
    if by_phone:
        args.append(digits)  # digits only: nothing for LIKE to misread
        conds.append(f"c.phone like '%' || ${len(args)} || '%'")
    # A whole number says who it is; a half-typed one is narrowed by the name.
    if by_name and len(digits) < 10:
        args.append(_like(name))
        n = len(args)
        conds.append(f"(lower(c.name) like ${n} || '%' or lower(c.name) like '% ' || ${n} || '%')")
    # Numbers that start with what she typed come first ($1 is the digits).
    first = "(c.phone like $1 || '%') desc," if by_phone else ""
    rows = await db.fetch(
        f"""
        select c.id, c.name, c.phone,
               (select count(*) from orders o where o.customer_id = c.id) as orders,
               (select max(o.created_at) from orders o where o.customer_id = c.id) as last_order,
               (select max(s.taken_on) from measurement_slips s where s.customer_id = c.id) as slip_on
        from customers c
        where {" and ".join(conds)}
        order by {first} last_order desc nulls last, c.name
        limit 6
        """,
        *args,
    )
    return JSONResponse({"customers": [
        {"id": str(r["id"]), "name": r["name"], "phone": r["phone"], "orders": r["orders"],
         "last_order": r["last_order"].date().isoformat() if r["last_order"] else None,
         "slip_on": r["slip_on"].isoformat() if r["slip_on"] else None}
        for r in rows
    ]})


@router.get("/customers/{cid}", response_class=HTMLResponse)
async def customer_detail(request: Request, cid: str):
    require(request, *OWNER)
    c = await db.fetchrow("select * from customers where id = $1", cid)
    if not c:
        raise HTTPException(404, "No such customer")
    slips = await db.fetch(
        """select s.*, o.order_no from measurement_slips s left join orders o on o.id = s.order_id
           where s.customer_id = $1 order by s.taken_on desc, s.created_at""", cid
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
    slip: list[UploadFile] = File([]),
    source: str = Form("customer"),
    note: str = Form(""),
):
    require(request, *OWNER)
    # Each photo is a slip of its own (a slip can run to two pages). A new
    # slip never overwrites an old one: all are kept, all dated.
    for key in await photos.upload_all("slips", [f for f in slip if f.filename]):
        await db.execute(
            """insert into measurement_slips (customer_id, photo_key, source, note, created_at)
               values ($1, $2, $3::measurement_source, nullif($4,''), clock_timestamp())""",
            cid, key, source, note.strip(),
        )
    return RedirectResponse(f"/customers/{cid}", status_code=303)
