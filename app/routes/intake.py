"""Taking a new order at the counter."""
import uuid
from datetime import timedelta

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db, photos, storage
from ..auth import OWNER, require
from ..helpers import as_date, money, normalise_phone
from ..web import shop_today, templates

router = APIRouter()

# Where the measurements can come from without a new photo of a slip.
SLIP_NOT_NEEDED = ("sample_garment", "on_file")

# What a photographed item is called when its description was left blank.
UNLABELLED = "something of theirs (not described)"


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
            "default_date": (shop_today() + timedelta(days=7)).isoformat(),
            # One per form: saving twice with it finds the first order.
            "intake_token": str(uuid.uuid4()),
        },
    )


def _token(v: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(v.strip())
    except (ValueError, AttributeError):
        return None


async def _by_token(conn, token):
    return await conn.fetchval("select id from orders where intake_token = $1", token) if token else None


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
    intake_token: str = Form(""),
    slip: list[UploadFile] = File([]),
    received_kinds: list[str] = Form([]),
):
    require(request, *OWNER)
    phone_clean = normalise_phone(phone)
    # One order per form, however many times Save is tapped (see 004).
    token = _token(intake_token)
    async with db.conn() as c:
        done = await _by_token(c, token)
    if done:
        return RedirectResponse(f"/orders/{done}?saved=1", status_code=303)

    # Measured from the customer: the slip is what the tailor cuts from, so a
    # photo of it is needed. Measured from a garment they brought, or already
    # on file: the garment or the file stands in for it. The form says so
    # before Save (slip-rule.js); this is for a page without that script.
    if measurement_source not in SLIP_NOT_NEEDED and not any(f.filename for f in slip):
        return templates.TemplateResponse(
            "refused.html",
            {"request": request, "title": "Order not saved",
             "message": "Add a photo of the measurement slip, or choose where else the "
                        "measurements come from. Everything you entered is still on this phone."},
            status_code=400)

    # Photos first: if storage fails, nothing is saved and her draft stays.
    # Each photo of the slip is a slip of its own (a slip can run to two pages).
    slip_keys = await photos.upload_all("slips", [f for f in slip if f.filename])
    # everything the customer handed over, photographed at intake. A row is
    # kept if it has a description OR a photo: a photo with the description
    # left blank used to be dropped without a word, and it is often the only
    # record of a customer's own cloth. Row i's photos come as received_photos_i.
    form = await request.form()
    legacy = photos.files(form, "received_photos")  # a page loaded before 006: one per row, by position
    received = []
    for i in range(max(len(received_kinds), len(legacy))):
        kind = received_kinds[i].strip() if i < len(received_kinds) else ""
        chosen = photos.files(form, f"received_photos_{i}") or legacy[i:i + 1]
        keys = await photos.upload_all("received", chosen)
        if kind or keys:
            received.append((kind or UNLABELLED, keys))
    uploaded = [*slip_keys, *(k for _, keys in received for k in keys)]

    async with db.conn() as c, c.transaction():
        if token:
            # A second tap waits here until the first has committed, then
            # finds its order below instead of making another.
            await c.execute("select pg_advisory_xact_lock(hashtext($1))", str(token))
            done = await _by_token(c, token)
        if not done:
            # Chosen from the suggestions (or a customer's page). Checked,
            # because it arrives from the form: an unknown id makes a new customer.
            cid = None
            if customer_id:
                try:
                    cid = await c.fetchval("select id from customers where id = $1::uuid", customer_id)
                except Exception:
                    cid = None
            if not cid:
                cid = await c.fetchval(
                    "insert into customers (name, phone) values ($1, $2) returning id",
                    name.strip(), phone_clean,
                )
            oid = await c.fetchval(
                """
                insert into orders (order_no, customer_id, garments, fabric, promised_date,
                                    advance_paid, total_amount, with_whom, intake_token)
                values (next_order_no(), $1, $2, $3::fabric_source, $4, $5, $6, nullif($7,''), $8)
                returning id
                """,
                cid, garments.strip(), fabric, as_date(promised_date),
                money(advance_paid), money(total_amount) if total_amount.strip() else None,
                with_whom.strip(), token,
            )
            # the measurement slip: a photograph, never typed fields. It is the
            # customer's, taken for this order.
            for key in slip_keys:
                await c.execute(
                    """insert into measurement_slips (customer_id, order_id, photo_key, source, note, created_at)
                       values ($1, $2, $3, $4::measurement_source, nullif($5,''), clock_timestamp())""",
                    cid, oid, key, measurement_source, measurement_note.strip(),
                )
            for kind, keys in received:
                item = await c.fetchval(
                    "insert into received_items (order_id, kind) values ($1, $2) returning id", oid, kind)
                await photos.add_to_item(c, item, keys)

    if done:  # the other tap won: its photos are the ones kept
        await storage.delete(uploaded)
        oid = done
    # ?saved=1 tells the phone the order exists, so it can drop its draft.
    return RedirectResponse(f"/orders/{oid}?saved=1", status_code=303)
