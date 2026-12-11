"""The cutting master's screen: his work in three places, in the order he
does it, so each shows only what he has to do there.

    To cut     not cut yet: the tape, then one heading per day, with the slip
    To assign  cut, and no tailor yet
    Stitching  cut and with a tailor, by tailor: for checking, nothing to do

Read from cutting_order (005): no money, no phone, first name only. Days are
counted from the shop's day (IST), not the database's (UTC).
"""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ... import db, storage
from ...auth import OWNER_CUTTER, require
from ...helpers import order_no_in
from ...web import shop_today, templates
from ..board.tape import day_groups, tape

router = APIRouter()

PLACES = [
    ("cut", "To cut"),
    ("assign", "To assign"),
    ("stitching", "Stitching"),
]


async def _orders(today, every=False):
    """Every order still being made (or every order at all, for the find box),
    with how far it is from its date."""
    rows = await db.fetch(
        """select o.*, s.name as tailor
           from cutting_order o left join staff s on s.id = o.assigned_to
           where $1 or o.status = 'not_done'
           order by o.promised_date, o.order_no""", every)
    out = []
    for r in rows:
        d = dict(r)
        d["days_left"] = (r["promised_date"] - today).days
        d["overdue"] = d["days_left"] < 0 and r["status"] == "not_done"
        d["due_soon"] = 0 <= d["days_left"] <= 2 and r["status"] == "not_done"
        out.append(d)
    return out


def _sort_out(rows):
    cut = [r for r in rows if not r["cut_at"]]
    assign = [r for r in rows if r["cut_at"] and not r["assigned_to"]]
    stitching = [r for r in rows if r["cut_at"] and r["assigned_to"]]
    return {"cut": cut, "assign": assign, "stitching": stitching}


def _alerts(places):
    late = sum(1 for r in places["cut"] if r["overdue"])
    late_assign = sum(1 for r in places["assign"] if r["overdue"] or r["due_soon"])
    return {
        "cut": (f"{late} late", f"{late} late") if late else None,
        "assign": (f"{late_assign} due", f"{late_assign} late or due soon") if late_assign else None,
        "stitching": None,
    }


def _find(rows, q):
    """By order number (any order, finished too), or among those still being
    made, by first name or what is being made. Only what he can already see:
    the view has no surname or phone to match on."""
    no, only = order_no_in(q)
    exact = [r for r in rows if r["order_no"].upper() == no]
    if only:
        return exact
    t = q.strip().lower()
    rest = [r for r in rows if r["status"] == "not_done" and r not in exact
            and (t in r["order_no"].lower() or t in r["customer_first_name"].lower()
                 or t in r["garments"].lower())]
    return exact + rest


async def _slips(rows, today):
    """The slip to cut from, for each order: the one taken with it, or for a
    repeat order measured "on file", the customer's latest, marked as such."""
    slips = {}
    for r in rows:
        latest = await db.fetchrow(
            """select photo_key, taken_on, note, order_id = $2 as own
               from measurement_slips where customer_id = $1
               order by (order_id = $2) is true desc, taken_on desc, created_at desc limit 1""",
            r["customer_id"], r["id"],
        )
        if latest:
            slips[r["id"]] = {
                "url": await storage.signed_url(latest["photo_key"]),
                "taken_on": latest["taken_on"],
                "note": latest["note"],
                "from_file": not latest["own"],
                "stale": (today - latest["taken_on"]).days > 365,
            }
    return slips


@router.get("/cutting", response_class=HTMLResponse)
async def cutting(request: Request, v: str = "cut", q: str = ""):
    who = require(request, *OWNER_CUTTER)
    today = shop_today()
    view = v if v in dict(PLACES) else "cut"
    rows = await _orders(today)
    places = _sort_out(rows)
    ctx = {"request": request, "who": who, "view": view, "places": PLACES,
           "counts": {k: len(v) for k, v in places.items()}, "alerts": _alerts(places),
           "q": q.strip(), "home": "/cutting", "find_hint": "Order no., name or garment",
           "today": today, "slips": {}, "staff": []}
    if ctx["q"]:
        shown = _find(await _orders(today, every=True), ctx["q"])
        view = "find"
        ctx.update(view=view, found=shown)
    else:
        shown = places[view]
    if view == "cut":
        ctx.update(tape=tape(shown, today), groups=day_groups(shown, today))
    elif view == "stitching":
        by: dict[str, list] = {}
        for r in shown:
            by.setdefault(r["tailor"] or r["with_whom"] or "Someone", []).append(r)
        ctx.update(people=list(by.items()))
    if view == "cut":
        ctx["slips"] = await _slips(shown, today)
    if view == "assign":
        ctx["staff"] = await db.fetch(
            "select id, name from staff where active and role = 'worker' order by name")
    ctx["rows"] = shown
    return templates.TemplateResponse("cutting.html", ctx)
