"""Banarasi Threads — order tracker.

Design rules this code follows, from the spec:
  * Three statuses only, set by hand. Overdue and due_soon are computed.
  * Payment moves independently of status. Collected does not mean paid.
  * Measurements are photographs. Nothing is extracted into fields.
  * Nothing is ever auto-sent to a customer. She sends, from her own WhatsApp.
"""
import hashlib
import os
import urllib.parse
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import FastAPI, Form, Request, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from itsdangerous import BadSignature, URLSafeSerializer

from . import db, storage

APP_PASSWORD = os.environ.get("APP_PASSWORD", "change-me")
SHOP_NAME = os.environ.get("SHOP_NAME", "Banarasi Threads")
CLOSING = os.environ.get("SHOP_CLOSING_TIME", "8pm")
PIN_SALT = os.environ.get("SESSION_SECRET", "dev-secret").encode()
signer = URLSafeSerializer(os.environ.get("SESSION_SECRET", "dev-secret"), "session")

app = FastAPI(docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


@app.on_event("startup")
async def _startup():
    await db.connect()


@app.on_event("shutdown")
async def _shutdown():
    await db.disconnect()


# ---------------------------------------------------------------- auth
# Name + PIN, not email + password. Nobody on a shop floor manages a password.
# APP_PASSWORD remains an owner master key, for first login and for the day
# somebody forgets their PIN.

def hash_pin(pin: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), PIN_SALT, 120_000).hex()


def session_of(request: Request) -> dict | None:
    raw = request.cookies.get("s")
    if not raw:
        return None
    try:
        v = signer.loads(raw)
        return v if isinstance(v, dict) else {"role": "owner", "name": "Owner", "id": None}
    except BadSignature:
        return None


def require(request: Request, *roles: str) -> dict:
    """Every protected route states which roles may reach it. No implicit access."""
    s = session_of(request)
    if not s:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    if roles and s["role"] not in roles:
        raise HTTPException(status_code=303, headers={"Location": "/"})
    return s


OWNER = ("owner",)
OWNER_CUTTER = ("owner", "cutting_master")
ANY_ROLE = ("owner", "cutting_master", "worker")


@app.exception_handler(HTTPException)
async def redirect_on_303(request: Request, exc: HTTPException):
    if exc.status_code == 303 and exc.headers and "Location" in exc.headers:
        return RedirectResponse(exc.headers["Location"], status_code=303)
    return HTMLResponse(f"<p>{exc.detail}</p>", status_code=exc.status_code)


@app.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    names = await db.fetch("select name, role from staff where active order by role, name")
    return templates.TemplateResponse(
        "login.html", {"request": request, "bad": False, "names": names}
    )


@app.post("/login")
async def login(request: Request, name: str = Form(""), pin: str = Form("")):
    who = None
    # owner master key: first login, and PIN recovery
    if pin and pin == APP_PASSWORD:
        row = await db.fetchrow("select * from staff where role = 'owner' and active limit 1")
        who = {"id": str(row["id"]), "name": row["name"], "role": "owner"} if row \
            else {"id": None, "name": "Owner", "role": "owner"}
    elif name.strip() and pin:
        row = await db.fetchrow(
            "select * from staff where lower(name) = lower($1) and active", name.strip()
        )
        if row and row["pin_hash"] == hash_pin(pin):
            who = {"id": str(row["id"]), "name": row["name"], "role": row["role"]}

    if not who:
        names = await db.fetch("select name, role from staff where active order by role, name")
        return templates.TemplateResponse(
            "login.html", {"request": request, "bad": True, "names": names}, status_code=401
        )

    r = RedirectResponse("/", status_code=303)
    r.set_cookie("s", signer.dumps(who), httponly=True, max_age=60 * 60 * 24 * 90,
                 samesite="lax", secure=True)
    return r


@app.get("/logout")
async def logout():
    r = RedirectResponse("/login", status_code=303)
    r.delete_cookie("s")
    return r


# ---------------------------------------------------------------- board

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """One entry point, three destinations."""
    who = require(request, *ANY_ROLE)
    if who["role"] == "cutting_master":
        return RedirectResponse("/cutting", status_code=303)
    if who["role"] == "worker":
        return RedirectResponse("/mine", status_code=303)
    return await board(request, who)


async def board(request: Request, who: dict):
    rows = await db.fetch(
        """
        select * from live_orders
        order by overdue desc, due_soon desc, promised_date asc
        """
    )
    counts = {
        "overdue": sum(1 for r in rows if r["overdue"]),
        "due_soon": sum(1 for r in rows if r["due_soon"]),
        "ready": sum(1 for r in rows if r["status"] == "done"),
    }
    away = await db.fetch("select * from off_site_now")
    return templates.TemplateResponse(
        "board.html",
        {"request": request, "orders": rows, "counts": counts, "away": away,
         "today": date.today(), "who": who},
    )


# ---------------------------------------------------------------- intake

@app.get("/new", response_class=HTMLResponse)
async def new_form(request: Request, customer_id: str | None = None):
    require(request, *OWNER)
    customer = None
    if customer_id:
        customer = await db.fetchrow("select * from customers where id = $1", customer_id)
    tailors = await db.fetch(
        "select distinct with_whom from orders where with_whom is not null order by 1"
    )
    return templates.TemplateResponse(
        "new.html",
        {
            "request": request,
            "customer": customer,
            "tailors": [t["with_whom"] for t in tailors],
            "default_date": (date.today() + timedelta(days=7)).isoformat(),
        },
    )


@app.post("/new")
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


# ---------------------------------------------------------------- one order

@app.get("/orders/{oid}", response_class=HTMLResponse)
async def order_detail(request: Request, oid: str):
    require(request, *OWNER)
    o = await db.fetchrow(
        """
        select o.*, c.name as customer_name, c.phone as customer_phone,
               coalesce(o.total_amount,0) - o.advance_paid as balance
        from orders o join customers c on c.id = o.customer_id
        where o.id = $1
        """,
        oid,
    )
    if not o:
        raise HTTPException(404, "No such order")

    items = await db.fetch("select * from received_items where order_id = $1 order by created_at", oid)
    slips = await db.fetch(
        """select * from measurement_slips where customer_id = $1
           order by taken_on desc limit 5""",
        o["customer_id"],
    )
    log = await db.fetch("select * from status_log where order_id = $1 order by at desc", oid)
    tailors = await db.fetch(
        "select distinct with_whom from orders where with_whom is not null order by 1"
    )

    item_urls = {r["id"]: await storage.signed_url(r["photo_key"]) for r in items}
    slip_urls = {r["id"]: await storage.signed_url(r["photo_key"]) for r in slips}

    pending_returns = [r for r in items if r["to_return"] and r["returned_at"] is None]

    return templates.TemplateResponse(
        "order.html",
        {
            "request": request, "o": o, "items": items, "slips": slips, "log": log,
            "item_urls": item_urls, "slip_urls": slip_urls,
            "tailors": [t["with_whom"] for t in tailors],
            "pending_returns": pending_returns,
            "stale_measurement": stale(slips),
        },
    )


@app.post("/orders/{oid}/status")
async def set_status(request: Request, oid: str, status: str = Form(...)):
    who = require(request, *ANY_ROLE)
    if status not in ("not_done", "done", "collected"):
        raise HTTPException(400, "Unknown status")

    if who["role"] == "worker":
        # only their own work, and never "collected" — that is a counter
        # action, tied to money and to handing back the customer's things.
        if status == "collected":
            raise HTTPException(status_code=303, headers={"Location": "/mine"})
        owns = await db.fetchval(
            "select 1 from orders where id = $1 and assigned_to = $2", oid, who["id"]
        )
        if not owns:
            raise HTTPException(status_code=303, headers={"Location": "/mine"})
        await db.execute(
            "update orders set status = $2::order_status where id = $1", oid, status
        )
        await db.execute(
            "update status_log set by_staff = $2 where order_id = $1 and by_staff is null",
            oid, who["id"],
        )
        return RedirectResponse("/mine", status_code=303)

    # Going back to not_done happens when a garment returns for alteration.
    # It is recorded in the log by the trigger, not hidden.
    await db.execute(
        "update orders set status = $2::order_status where id = $1", oid, status
    )
    if status == "done":
        return RedirectResponse(f"/orders/{oid}/message", status_code=303)
    return RedirectResponse(f"/orders/{oid}", status_code=303)


@app.post("/orders/{oid}/with")
async def set_tailor(request: Request, oid: str, with_whom: str = Form("")):
    require(request, *OWNER_CUTTER)
    await db.execute(
        "update orders set with_whom = nullif($2,'') where id = $1", oid, with_whom.strip()
    )
    return RedirectResponse(f"/orders/{oid}", status_code=303)


@app.post("/orders/{oid}/payment")
async def set_payment(
    request: Request, oid: str,
    payment: str = Form(...), total_amount: str = Form(""), advance_paid: str = Form(""),
):
    require(request, *OWNER)
    if payment not in ("unpaid", "part_paid", "settled"):
        raise HTTPException(400, "Unknown payment state")
    await db.execute(
        """
        update orders set payment = $2::payment_state,
               total_amount = coalesce(nullif($3,'')::numeric, total_amount),
               advance_paid = coalesce(nullif($4,'')::numeric, advance_paid)
        where id = $1
        """,
        oid, payment, total_amount.strip(), advance_paid.strip(),
    )
    return RedirectResponse(f"/orders/{oid}", status_code=303)


@app.post("/orders/{oid}/return/{item_id}")
async def mark_returned(request: Request, oid: str, item_id: str):
    require(request, *OWNER)
    await db.execute(
        "update received_items set returned_at = now() where id = $1 and order_id = $2",
        item_id, oid,
    )
    return RedirectResponse(f"/orders/{oid}", status_code=303)


# ------------------------------------------------- the message she sends
# Composed here, sent by her. Never automatic: a wrong balance in a
# customer's hand is worse than a message sent a minute later.

@app.get("/orders/{oid}/message", response_class=HTMLResponse)
async def ready_message(request: Request, oid: str):
    require(request, *OWNER)
    o = await db.fetchrow(
        """
        select o.*, c.name as customer_name, c.phone as customer_phone,
               coalesce(o.total_amount,0) - o.advance_paid as balance
        from orders o join customers c on c.id = o.customer_id where o.id = $1
        """,
        oid,
    )
    if not o:
        raise HTTPException(404, "No such order")

    lines = [f"Your {o['garments']} are ready for collection.",
             f"We're open until {CLOSING} today."]
    if o["balance"] and o["balance"] > 0:
        lines.append(f"Balance due is ₹{o['balance']:,.0f}.")
    text = "\n\n".join(lines)

    wa = "https://wa.me/" + wa_number(o["customer_phone"]) + "?text=" + urllib.parse.quote(text)
    return templates.TemplateResponse(
        "message.html",
        {"request": request, "o": o, "text": text, "wa": wa,
         "already_sent": o["ready_notified_at"]},
    )


@app.post("/orders/{oid}/message/sent")
async def mark_message_sent(request: Request, oid: str):
    require(request, *OWNER)
    await db.execute(
        "update orders set ready_notified_at = now() where id = $1 and ready_notified_at is null",
        oid,
    )
    return RedirectResponse(f"/orders/{oid}", status_code=303)


# ---------------------------------------------------------------- customers

@app.get("/customers", response_class=HTMLResponse)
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


@app.get("/customers/{cid}", response_class=HTMLResponse)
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


@app.post("/customers/{cid}/slip")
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


# ---------------------------------------------------------------- money owed

@app.get("/outstanding", response_class=HTMLResponse)
async def outstanding(request: Request):
    require(request, *OWNER)
    rows = await db.fetch("select * from outstanding")
    total = sum(r["amount_due"] for r in rows) if rows else 0
    return templates.TemplateResponse(
        "outstanding.html", {"request": request, "rows": rows, "total": total}
    )


# ------------------------------------------------- the cutting master
# Sees: what needs cutting, the measurement slip, who it is assigned to.
# Does not see: money, phone numbers, surnames, the customer list.

@app.get("/cutting", response_class=HTMLResponse)
async def cutting(request: Request):
    who = require(request, *OWNER_CUTTER)
    rows = await db.fetch(
        """
        select * from cutting_queue
        order by is_cut asc, overdue desc, promised_date asc
        """
    )
    slips = {}
    for r in rows:
        if r["is_cut"]:
            continue
        latest = await db.fetchrow(
            """select photo_key, taken_on, note from measurement_slips
               where customer_id = $1 order by taken_on desc limit 1""",
            r["customer_id"],
        )
        if latest:
            slips[r["id"]] = {
                "url": await storage.signed_url(latest["photo_key"]),
                "taken_on": latest["taken_on"],
                "note": latest["note"],
                "stale": (date.today() - latest["taken_on"]).days > 365,
            }
    staff = await db.fetch(
        "select id, name from staff where active and role = 'worker' order by name"
    )
    return templates.TemplateResponse(
        "cutting.html",
        {"request": request, "rows": rows, "slips": slips, "staff": staff,
         "who": who, "uncut": sum(1 for r in rows if not r["is_cut"])},
    )


@app.post("/orders/{oid}/cut")
async def mark_cut(request: Request, oid: str):
    who = require(request, *OWNER_CUTTER)
    await db.execute(
        """update orders set cut_at = now(), cut_by = $2
           where id = $1 and cut_at is null""",
        oid, who["id"],
    )
    return RedirectResponse("/cutting", status_code=303)


@app.post("/orders/{oid}/assign")
async def assign(request: Request, oid: str, assigned_to: str = Form("")):
    require(request, *OWNER_CUTTER)
    sid = assigned_to.strip() or None
    name = None
    if sid:
        name = await db.fetchval("select name from staff where id = $1", sid)
    await db.execute(
        "update orders set assigned_to = $2, with_whom = $3 where id = $1", oid, sid, name
    )
    return RedirectResponse(request.headers.get("referer", "/cutting"), status_code=303)


# ------------------------------------------------------------- a worker
# Sees only their own assigned work: the garment and the date.
# No customer, no phone, no money. If a tailor leaves, the customer list
# does not leave with them.

@app.get("/mine", response_class=HTMLResponse)
async def my_work(request: Request):
    who = require(request, *ANY_ROLE)
    if not who["id"]:
        return templates.TemplateResponse(
            "worker.html", {"request": request, "rows": [], "who": who, "noid": True}
        )
    rows = await db.fetch(
        """
        select * from worker_queue where assigned_to = $1
        order by overdue desc, promised_date asc
        """,
        who["id"],
    )
    return templates.TemplateResponse(
        "worker.html", {"request": request, "rows": rows, "who": who, "noid": False}
    )


# --------------------------------------------------------- staff, owner only

@app.get("/staff", response_class=HTMLResponse)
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


@app.post("/staff")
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


@app.post("/staff/{sid}/remove")
async def staff_remove(request: Request, sid: str):
    require(request, *OWNER)
    # deactivated, never deleted: the status log still refers to them
    await db.execute("update staff set active = false where id = $1", sid)
    return RedirectResponse("/staff", status_code=303)


@app.post("/orders/{oid}/offsite")
async def toggle_offsite(request: Request, oid: str, off: str = Form("1")):
    require(request, *OWNER_CUTTER)
    going_out = off == "1"
    await db.execute(
        """update orders
              set off_site = $2,
                  off_site_since = case when $2 then coalesce(off_site_since, now()) else null end
            where id = $1""",
        oid, going_out,
    )
    return RedirectResponse(request.headers.get("referer", "/cutting"), status_code=303)


@app.get("/healthz")
async def healthz():
    await db.fetchval("select 1")
    store_ok, store_msg = await storage.check()
    # the database is what Render health-checks on; storage is reported but
    # does not take the service down, since orders still work without photos
    return {"ok": True, "db": "ok", "storage": store_msg}


# ---------------------------------------------------------------- helpers

def normalise_phone(p: str) -> str:
    """Strip to the last 10 digits. Stops the same customer appearing three times."""
    digits = "".join(ch for ch in p if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def wa_number(p: str) -> str:
    d = normalise_phone(p)
    return "91" + d if len(d) == 10 else d


def money(v: str) -> Decimal:
    """numeric columns want Decimal, not float. Money is never a float."""
    try:
        return Decimal(str(v).replace(",", "").replace("\u20b9", "").strip() or "0")
    except (InvalidOperation, ValueError):
        return Decimal("0")


def as_date(v: str) -> date:
    """asyncpg binds by Python type: a date column needs a date object."""
    return date.fromisoformat(str(v).strip())


def stale(slips) -> bool:
    """Measurements older than a year are flagged, never silently trusted."""
    if not slips:
        return False
    return (date.today() - slips[0]["taken_on"]).days > 365
