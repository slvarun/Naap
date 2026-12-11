"""Saving the Edit order form, in one transaction, one step per part of the
page. Each step makes its changes and says what it changed, in words, for
the order's History; photo keys no row points to any more go in `dropped`,
to be deleted from storage after the commit."""
from ... import photos
from ...helpers import normalise_phone
from ...web import rupees
from .edit_input import FABRIC, PAYMENT, SOURCES, Edit


def _n(n: int, what: str) -> str:
    return f"a {what}" if n == 1 else f"{n} {what}s"


def _d(v):
    return v.strftime("%d %b") if v else "none"


async def save(c, oid, o, e: Edit, items, slips, had) -> tuple[list, list]:
    """Every change, and a line in History. Returns (said, dropped)."""
    said, dropped = [], []
    cust = await _customer(c, oid, o, e, said)
    await _order(c, oid, o, e, cust, said)
    await _items(c, oid, e, items, had, said, dropped)
    await _slips(c, oid, e, cust, slips, said, dropped)
    if said:
        await c.execute(
            """insert into status_log (order_id, from_status, to_status, with_whom, note, source)
               values ($1, $2::order_status, $2::order_status, nullif($3, ''), $4, 'edit')""",
            oid, o["status"], e.with_whom, "; ".join(said),
        )
    return said, dropped


async def _customer(c, oid, o, e: Edit, said):
    """Put the customer's name or phone right, or move the order to someone
    else. Returns the id of the customer the order is for after this."""
    cust = o["customer_id"]
    if e.action == "fix":
        name, phone = e.text("fix_name"), normalise_phone(e.text("fix_phone"))
        if (name, phone) != (o["customer_name"], o["customer_phone"]):
            await c.execute("update customers set name = $2, phone = $3 where id = $1",
                            cust, name, phone)
            if name != o["customer_name"]:
                said.append(f"customer's name {o['customer_name']} → {name}")
            if phone != o["customer_phone"]:
                said.append(f"{name}'s phone {o['customer_phone']} → {phone}")
    elif e.action == "switch":
        if e.switch_to:
            cust, who = e.switch_to["id"], e.switch_to["name"]
        else:
            who = e.text("name")
            cust = await c.fetchval("insert into customers (name, phone) values ($1, $2) returning id",
                                    who, normalise_phone(e.text("phone")))
        if cust != o["customer_id"]:
            said.append(f"moved from {o['customer_name']} to {who}")
            # the slip taken for this order measured the person it is for
            await c.execute("update measurement_slips set customer_id = $2 where order_id = $1",
                            oid, cust)
    return cust


async def _order(c, oid, o, e: Edit, cust, said):
    """The work, the dates, the fabric, who has it, the money."""
    if e.garments != o["garments"]:
        said.append(f"what's being made: {o['garments']} → {e.garments}")
    if e.promised != o["promised_date"]:
        said.append(f"ready by {_d(o['promised_date'])} → {_d(e.promised)}")
    if e.trial != o["trial_date"]:
        said.append(f"trial {_d(o['trial_date'])} → {_d(e.trial)}")
    if e.fabric != o["fabric"]:
        said.append(f"fabric {FABRIC[o['fabric']]} → {FABRIC[e.fabric]}")
    if (e.with_whom or None) != o["with_whom"]:
        said.append(f"with {o['with_whom'] or 'nobody'} → {e.with_whom or 'nobody'}")
    if e.total != o["total_amount"]:
        said.append(f"total {rupees(o['total_amount']) if o['total_amount'] is not None else 'not set'}"
                    f" → {rupees(e.total) if e.total is not None else 'not set'}")
    if e.paid != o["advance_paid"]:
        said.append(f"paid {rupees(o['advance_paid'])} → {rupees(e.paid)}")
    if e.payment != o["payment"]:
        said.append(f"payment {PAYMENT[o['payment']]} → {PAYMENT[e.payment]}")
    await c.execute(
        """update orders set customer_id = $2, garments = $3, promised_date = $4,
                  trial_date = $5, fabric = $6::fabric_source, with_whom = nullif($7, ''),
                  total_amount = $8, advance_paid = $9, payment = $10::payment_state
           where id = $1""",
        oid, cust, e.garments, e.promised, e.trial, e.fabric, e.with_whom,
        e.total, e.paid, e.payment,
    )


async def _items(c, oid, e: Edit, items, had, said, dropped):
    """What they left with us: removed, renamed, given back, photos removed
    or added; and new things."""
    for r in items:
        rid = r["id"]
        mine = [p for p in had if p["item_id"] == rid]
        if e.ticked(f"remove_{rid}"):
            await c.execute("delete from received_items where id = $1", rid)  # its photos go with it
            dropped += [p["photo_key"] for p in mine]
            said.append(f"removed {r['kind']}")
            continue
        kind = e.text(f"kind_{rid}") or r["kind"]
        back_now = e.ticked(f"returned_{rid}")
        if kind != r["kind"]:
            said.append(f"renamed {r['kind']} to {kind}")
        off = [p for p in mine if e.ticked(f"remove_photo_{p['id']}")]
        if off:
            await c.execute("delete from received_item_photos where id = any($1::uuid[])",
                            [p["id"] for p in off])
            dropped += [p["photo_key"] for p in off]
            said.append(f"removed {_n(len(off), 'photo')} of {kind}")
        if e.added[rid]:
            await photos.add_to_item(c, rid, e.added[rid])
            said.append(f"added {_n(len(e.added[rid]), 'photo')} of {kind}")
        if back_now != (r["returned_at"] is not None):
            said.append(f"{kind} {'given back' if back_now else 'not given back after all'}")
        await c.execute(
            """update received_items set kind = $2,
                      returned_at = case when $3 then coalesce(returned_at, now()) end
               where id = $1""",
            rid, kind, back_now,
        )
    for kind, keys in e.new_items:
        item = await c.fetchval(
            "insert into received_items (order_id, kind) values ($1, $2) returning id", oid, kind)
        await photos.add_to_item(c, item, keys)
        said.append(f"added {kind}" + (f" with {_n(len(keys), 'photo')}" if keys else ""))


async def _slips(c, oid, e: Edit, cust, slips, said, dropped):
    """Measurement slips removed, and new ones: each photo a slip of its own."""
    gone = [s for s in slips if e.ticked(f"remove_slip_{s['id']}")]
    if gone:
        await c.execute("delete from measurement_slips where id = any($1::uuid[])", [s["id"] for s in gone])
        dropped += [s["photo_key"] for s in gone]
        said.append(f"removed {_n(len(gone), 'measurement slip')}")
    if e.slip_keys:
        source = e.text("measurement_source") if e.text("measurement_source") in SOURCES else "customer"
        for key in e.slip_keys:
            await c.execute(
                """insert into measurement_slips (customer_id, order_id, photo_key, source, note, created_at)
                   values ($1, $2, $3, $4::measurement_source, nullif($5, ''), clock_timestamp())""",
                cust, oid, key, source, e.text("measurement_note"),
            )
        n = len(e.slip_keys)
        said.append("new measurement slip" + (f" ({n} photos)" if n > 1 else ""))
