"""Taking a new order at the counter."""
from datetime import date, timedelta

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db, storage
from ..auth import OWNER, require
from ..helpers import as_date, money, normalise_phone
from ..web import templates

router = APIRouter()


async def tailor_names() -> list[str]:
    rows = await db.fetch(
        "select distinct with_whom from orders where with_whom is not null order by 1"
    )
    return [t["with_whom"] for t in rows]


@router.get("/new", response_class=HTMLResponse)
async def new_form(request: Request, customer_id: str | None = None):
    require(request, *OWNER)
    customer = None
    if customer_id:
        customer = await db.fetchrow("select * from customers where id = $1", customer_id)
    return templates.TemplateResponse(
        "new.html",
        {
            "request": request,
            "customer": customer,
            "tailors": await tailor_names(),
            "default_date": (date.today() + timedelta(days=7)).isoformat(),
        },
    )


@router.post("/new")
async def create_order(
    request: Request,
    name: str = Form(...),
    phone: str = Form(...),
    garments: str = Form(...),
    promised_date: str = Form(...),
    fabric: str = Form("customer"),
    advance_paid: str = Form("0"),
    total_amount: str = Form(""),
    with_whom: str = Form(""),
    customer_id: str = Form(""),
    measurement_source: str = Form("customer"),
    measurement_note: str = Form(""),
    slip: UploadFile | None = File(None),
    received_kinds: list[str] = Form([]),
    received_photos: list[UploadFile] = File([]),
):
    require(request, *OWNER)
    phone_clean = normalise_phone(phone)

    if customer_id:
        cid = customer_id
    else:
        cid = await db.fetchval(
            """insert into customers (name, phone) values ($1, $2) returning id""",
            name.strip(), phone_clean,
        )

    order_no = await db.fetchval("select next_order_no()")
    oid = await db.fetchval(
        """
        insert into orders (order_no, customer_id, garments, fabric, promised_date,
                            advance_paid, total_amount, with_whom)
        values ($1, $2, $3, $4::fabric_source, $5, $6, $7, nullif($8,''))
        returning id
        """,
        order_no, cid, garments.strip(), fabric, as_date(promised_date),
        money(advance_paid), money(total_amount) if total_amount.strip() else None,
        with_whom.strip(),
    )

    # the measurement slip: a photograph, never typed fields
    if slip is not None and slip.filename:
        data = await slip.read()
        if data:
            key = await storage.upload("slips", slip.filename, data, slip.content_type)
            await db.execute(
                """insert into measurement_slips (customer_id, photo_key, source, note)
                   values ($1, $2, $3::measurement_source, nullif($4,''))""",
                cid, key, measurement_source, measurement_note.strip(),
            )

    # everything the customer handed over, photographed at intake
    for i, kind in enumerate(received_kinds):
        if not kind.strip():
            continue
        key = None
        if i < len(received_photos):
            f = received_photos[i]
            if f and f.filename:
                raw = await f.read()
                if raw:
                    key = await storage.upload("received", f.filename, raw, f.content_type)
        await db.execute(
            """insert into received_items (order_id, kind, photo_key)
               values ($1, $2, $3)""",
            oid, kind.strip(), key,
        )

    return RedirectResponse(f"/orders/{oid}", status_code=303)
