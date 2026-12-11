"""A tailor's own screen: what they are working on, and the queue of cut
orders nobody has yet, which they can take for themselves.

Sees only the garment and the date. No customer, no phone, no money:
worker_queue does not even select them. If a tailor leaves, the customer list
does not leave with them.

One order at a time: a tailor with an unfinished order can't take another
from the queue. The cutting master can still give a busy tailor more work;
this rule is only for taking. Nothing here is counted per person.
"""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db
from ..auth import ANY_ROLE, require
from ..helpers import order_no_in
from ..web import shop_today, templates

router = APIRouter()

WORKER = ("worker",)


def _days(rows, today):
    """The view counts days in UTC; the shop counts them in India."""
    out = []
    for r in rows:
        d = dict(r)
        d["days_left"] = (r["promised_date"] - today).days
        d["overdue"] = d["days_left"] < 0 and r["status"] == "not_done"
        out.append(d)
    return out


def _find(queue, everything, q):
    """By order number, or by what is being made. An order number that isn't
    in the queue says why, without saying who has it."""
    no, only = order_no_in(q)
    hit = [r for r in queue if r["order_no"].upper() == no]
    if not hit and no:
        other = next((r for r in everything if r["order_no"].upper() == no), None)
        if other:
            why = ("it isn't cut yet" if not other["is_cut"]
                   else "it's finished" if other["status"] != "not_done"
                   else "someone is already on it")
            return hit, f"{other['order_no']} isn't waiting for a tailor: {why}."
    if only:
        return hit, None if hit else f"No order {no} is waiting for a tailor."
    t = q.strip().lower()
    return hit + [r for r in queue if r not in hit and t in r["garments"].lower()], None


@router.get("/mine", response_class=HTMLResponse)
async def my_work(request: Request, q: str = "", problem: str = "", took: str = ""):
    who = require(request, *ANY_ROLE)
    ctx = {"request": request, "who": who, "q": q.strip(), "problem": problem, "took": took,
           "rows": [], "queue": [], "why": None, "noid": not who["id"]}
    if ctx["noid"]:
        return templates.TemplateResponse("worker.html", ctx)
    today = shop_today()
    rows = _days(await db.fetch(
        """select * from worker_queue where assigned_to = $1
           order by status = 'done', promised_date, order_no""", who["id"]), today)
    # Cut, unfinished, and nobody on it: soonest due first.
    queue = _days(await db.fetch(
        """select * from worker_queue
           where assigned_to is null and is_cut and status = 'not_done'
           order by promised_date, order_no"""), today)
    ctx.update(rows=rows, busy=next((r for r in rows if r["status"] == "not_done"), None),
               waiting=len(queue))
    if ctx["q"]:
        everything = await db.fetch("select order_no, is_cut, status from worker_queue")
        queue, ctx["why"] = _find(queue, everything, ctx["q"])
    ctx["queue"] = queue
    return templates.TemplateResponse("worker.html", ctx)


@router.post("/orders/{oid}/claim")
async def claim(request: Request, oid: str):
    """Take a cut order nobody has yet. Checked in one transaction, under a
    lock per tailor: two taps (or two phones) can't take two orders, and two
    tailors can't take the same one: the update only matches an order that
    still has nobody."""
    who = require(request, *WORKER)
    if not who["id"]:
        return RedirectResponse("/mine", status_code=303)
    async with db.conn() as c, c.transaction():
        await c.execute("select pg_advisory_xact_lock(hashtext('claim:' || $1))", str(who["id"]))
        busy = await c.fetchval(
            "select order_no from orders where assigned_to = $1 and status = 'not_done' limit 1",
            who["id"])
        if busy:
            return RedirectResponse("/mine?problem=busy", status_code=303)
        took = await c.fetchval(
            """update orders set assigned_to = $2, with_whom = $3
               where id = $1 and assigned_to is null and cut_at is not null
                 and status = 'not_done'
               returning order_no""",
            oid, who["id"], who["name"])
    if not took:
        return RedirectResponse("/mine?problem=gone", status_code=303)
    return RedirectResponse(f"/mine?took={took}", status_code=303)


@router.post("/orders/{oid}/release")
async def release(request: Request, oid: str):
    """Put one's own unfinished order back in the queue (taken by mistake)."""
    who = require(request, *WORKER)
    await db.execute(
        """update orders set assigned_to = null, with_whom = null
           where id = $1 and assigned_to = $2 and status = 'not_done'""",
        oid, who["id"])
    return RedirectResponse("/mine", status_code=303)
