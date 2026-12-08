"""Editing an order after it was taken: every field, on one page.

Status, payment and "who is making it" also keep their quick controls on the
order page. This page is for putting right anything that was entered wrong
or has changed: the customer, the work, the dates, the money, what they left
with us, and the measurement slip.

Every save that changes something is written to the order's History
(status_log with source='edit', from_status = to_status), so a moved date or
a changed total is never silent. The status trigger is untouched: an edit
cannot change the status, that stays a deliberate tap on the order page.
"""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.datastructures import UploadFile

from .. import db, storage
from ..auth import OWNER, require
from ..helpers import as_date, money, normalise_phone
from ..web import rupees, templates
from .intake import UNLABELLED, tailor_names

router = APIRouter()

FABRIC = {"customer": "Customer's", "shop": "Ours", "both": "Both"}
PAYMENT = {"unpaid": "Unpaid", "part_paid": "Part paid", "settled": "Settled"}
SOURCES = ("customer", "sample_garment", "on_file")


async def _load(oid: str):
    o = await db.fetchrow(
        """select o.*, c.name as customer_name, c.phone as customer_phone,
                  (select count(*) from orders x where x.customer_id = o.customer_id
                    and x.id <> o.id) as other_orders
           from orders o join customers c on c.id = o.customer_id where o.id = $1""",
        oid,
    )
    if not o:
        raise HTTPException(404, "No such order")
    return o


@router.get("/orders/{oid}/edit", response_class=HTMLResponse)
async def edit_form(request: Request, oid: str, problem: str = ""):
    require(request, *OWNER)
    o = await _load(oid)
    items = await db.fetch(
        "select * from received_items where order_id = $1 order by created_at", oid
    )
    slips = await db.fetch(
        """select * from measurement_slips where order_id = $1
           order by taken_on desc, created_at desc""",
        oid,
    )
    urls = {r["id"]: await storage.signed_url(r["photo_key"]) for r in [*items, *slips]}
    return templates.TemplateResponse(
        "edit.html",
        {"request": request, "o": o, "items": items, "slips": slips, "urls": urls,
         "tailors": await tailor_names(), "fabric": FABRIC, "payment": PAYMENT,
         "problem": problem},
    )


def _file(form, name) -> UploadFile | None:
    f = form.get(name)
    return f if isinstance(f, UploadFile) and f.filename else None


async def _upload(prefix: str, f: UploadFile | None) -> str | None:
    if f is None:
        return None
    data = await f.read()
    return await storage.upload(prefix, f.filename, data, f.content_type) if data else None


def _d(v):
    return v.strftime("%d %b") if v else "none"


@router.post("/orders/{oid}/edit")
async def save_edit(request: Request, oid: str):
    require(request, *OWNER)
    o = await _load(oid)
    form = await request.form()

    def text(k: str) -> str:
        v = form.get(k)
        return v.strip() if isinstance(v, str) else ""

    def back(problem: str):
        return RedirectResponse(f"/orders/{oid}/edit?problem={problem}", status_code=303)

    # ---- read and check everything before touching anything
    garments = text("garments")
    if not garments:
        return back("garments")
    try:
        promised = as_date(text("promised_date"))
        trial = as_date(text("trial_date")) if text("trial_date") else None
    except ValueError:
        return back("date")
    fabric = text("fabric") if text("fabric") in FABRIC else o["fabric"]
    payment = text("payment") if text("payment") in PAYMENT else o["payment"]
    total = money(text("total_amount")) if text("total_amount") else None
    paid = money(text("advance_paid"))
    with_whom = text("with_whom")

    action = text("customer_action") or "keep"
    if action == "fix" and not (text("fix_name") and normalise_phone(text("fix_phone"))):
        return back("customer")
    switch_to = None
    if action == "switch":
        cid = text("customer_id")
        if cid:
            try:
                switch_to = await db.fetchrow("select id, name from customers where id = $1::uuid", cid)
            except Exception:
                switch_to = None
        if not switch_to and not (text("name") and normalise_phone(text("phone"))):
            return back("customer")

    items = await db.fetch("select * from received_items where order_id = $1", oid)
    slips = await db.fetch("select id from measurement_slips where order_id = $1", oid)

    # ---- photos first: if storage fails, nothing in the database has changed
    item_photos = {r["id"]: await _upload("received", _file(form, f"photo_{r['id']}")) for r in items}
    new_items = []
    kinds, files = form.getlist("received_kinds"), form.getlist("received_photos")
    for i in range(max(len(kinds), len(files))):
        kind = kinds[i].strip() if i < len(kinds) and isinstance(kinds[i], str) else ""
        f = files[i] if i < len(files) and isinstance(files[i], UploadFile) and files[i].filename else None
        key = await _upload("received", f)
        if kind or key:
            new_items.append((kind or UNLABELLED, key))
    slip_key = await _upload("slips", _file(form, "slip"))

    # ---- then every change in one transaction, and a line in History
    said = []
    async with db.conn() as c, c.transaction():
        cust = o["customer_id"]
        if action == "fix":
            name, phone = text("fix_name"), normalise_phone(text("fix_phone"))
            if (name, phone) != (o["customer_name"], o["customer_phone"]):
                await c.execute("update customers set name = $2, phone = $3 where id = $1",
                                cust, name, phone)
                if name != o["customer_name"]:
                    said.append(f"customer's name {o['customer_name']} → {name}")
                if phone != o["customer_phone"]:
                    said.append(f"{name}'s phone {o['customer_phone']} → {phone}")
        elif action == "switch":
            if switch_to:
                cust, who = switch_to["id"], switch_to["name"]
            else:
                who = text("name")
                cust = await c.fetchval("insert into customers (name, phone) values ($1, $2) returning id",
                                        who, normalise_phone(text("phone")))
            if cust != o["customer_id"]:
                said.append(f"moved from {o['customer_name']} to {who}")
                # the slip taken for this order measured the person it is for
                await c.execute("update measurement_slips set customer_id = $2 where order_id = $1",
                                oid, cust)

        if garments != o["garments"]:
            said.append(f"what's being made: {o['garments']} → {garments}")
        if promised != o["promised_date"]:
            said.append(f"ready by {_d(o['promised_date'])} → {_d(promised)}")
        if trial != o["trial_date"]:
            said.append(f"trial {_d(o['trial_date'])} → {_d(trial)}")
        if fabric != o["fabric"]:
            said.append(f"fabric {FABRIC[o['fabric']]} → {FABRIC[fabric]}")
        if (with_whom or None) != o["with_whom"]:
            said.append(f"with {o['with_whom'] or 'nobody'} → {with_whom or 'nobody'}")
        if total != o["total_amount"]:
            said.append(f"total {rupees(o['total_amount']) if o['total_amount'] is not None else 'not set'}"
                        f" → {rupees(total) if total is not None else 'not set'}")
        if paid != o["advance_paid"]:
            said.append(f"paid {rupees(o['advance_paid'])} → {rupees(paid)}")
        if payment != o["payment"]:
            said.append(f"payment {PAYMENT[o['payment']]} → {PAYMENT[payment]}")
        await c.execute(
            """update orders set customer_id = $2, garments = $3, promised_date = $4,
                      trial_date = $5, fabric = $6::fabric_source, with_whom = nullif($7, ''),
                      total_amount = $8, advance_paid = $9, payment = $10::payment_state
               where id = $1""",
            oid, cust, garments, promised, trial, fabric, with_whom, total, paid, payment,
        )

        for r in items:
            rid = r["id"]
            if form.get(f"remove_{rid}"):
                await c.execute("delete from received_items where id = $1", rid)
                said.append(f"removed {r['kind']}")
                continue
            kind = text(f"kind_{rid}") or r["kind"]
            back_now = bool(form.get(f"returned_{rid}"))
            key = item_photos[rid] or r["photo_key"]
            if kind != r["kind"]:
                said.append(f"renamed {r['kind']} to {kind}")
            if item_photos[rid]:
                said.append(f"{'new' if r['photo_key'] else 'added'} photo of {kind}")
            if back_now != (r["returned_at"] is not None):
                said.append(f"{kind} {'given back' if back_now else 'not given back after all'}")
            await c.execute(
                """update received_items set kind = $2, photo_key = $3,
                          returned_at = case when $4 then coalesce(returned_at, now()) end
                   where id = $1""",
                rid, kind, key, back_now,
            )
        for kind, key in new_items:
            await c.execute("insert into received_items (order_id, kind, photo_key) values ($1, $2, $3)",
                            oid, kind, key)
            said.append(f"added {kind}" + (" with a photo" if key else ""))

        gone = [s["id"] for s in slips if form.get(f"remove_slip_{s['id']}")]
        if gone:
            await c.execute("delete from measurement_slips where id = any($1::uuid[])", gone)
            said.append(f"removed {len(gone)} measurement slip{'' if len(gone) == 1 else 's'}")
        if slip_key:
            source = text("measurement_source") if text("measurement_source") in SOURCES else "customer"
            await c.execute(
                """insert into measurement_slips (customer_id, order_id, photo_key, source, note)
                   values ($1, $2, $3, $4::measurement_source, nullif($5, ''))""",
                cust, oid, slip_key, source, text("measurement_note"),
            )
            said.append("new measurement slip")

        if said:
            await c.execute(
                """insert into status_log (order_id, from_status, to_status, with_whom, note, source)
                   values ($1, $2::order_status, $2::order_status, nullif($3, ''), $4, 'edit')""",
                oid, o["status"], with_whom, "; ".join(said),
            )

    return RedirectResponse(f"/orders/{oid}?edited={len(said)}", status_code=303)


# ---------------------------------------------------------------- delete
# For an order taken by mistake or twice. It cannot be undone: the order,
# its History and what was recorded as left with us (and those photos) go.
# The customer and their measurement slips stay: they belong to the customer.
# When money was paid or their things are still here, she types the order
# number, so a stray tap can never lose a record of someone's cloth.

async def _at_stake(oid: str):
    o = await _load(oid)
    with_us = await db.fetch(
        """select kind from received_items where order_id = $1
           and to_return and returned_at is null order by created_at""", oid)
    n_items = await db.fetchval("select count(*) from received_items where order_id = $1", oid)
    must_type = o["advance_paid"] > 0 or bool(with_us)
    return o, with_us, n_items, must_type


@router.get("/orders/{oid}/delete", response_class=HTMLResponse)
async def delete_form(request: Request, oid: str, wrong: int = 0):
    require(request, *OWNER)
    o, with_us, n_items, must_type = await _at_stake(oid)
    return templates.TemplateResponse(
        "delete.html",
        {"request": request, "o": o, "with_us": with_us, "n_items": n_items,
         "must_type": must_type, "wrong": wrong},
    )


@router.post("/orders/{oid}/delete")
async def delete_order(request: Request, oid: str):
    require(request, *OWNER)
    o, with_us, n_items, must_type = await _at_stake(oid)
    form = await request.form()
    typed = str(form.get("confirm_no") or "").strip().upper().replace(" ", "")
    if must_type and typed != o["order_no"].upper():
        return RedirectResponse(f"/orders/{oid}/delete?wrong=1", status_code=303)
    keys = [r["photo_key"] for r in await db.fetch(
        "select photo_key from received_items where order_id = $1 and photo_key is not null", oid)]
    # received_items and status_log go with it (on delete cascade)
    await db.execute("delete from orders where id = $1", oid)
    await storage.delete(keys)
    return RedirectResponse(f"/?deleted={o['order_no']}", status_code=303)
