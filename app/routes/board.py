"""The owner's live board, and the one entry point that sends each role home."""
from datetime import date, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db
from ..auth import ANY_ROLE, require
from ..web import templates

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """One entry point, three destinations."""
    who = require(request, *ANY_ROLE)
    if who["role"] == "cutting_master":
        return RedirectResponse("/cutting", status_code=303)
    if who["role"] == "worker":
        return RedirectResponse("/mine", status_code=303)
    return await board(request, who)


TAPE_DAYS = 7  # today and the six days after it


def tape(rows, today: date) -> list[dict]:
    """The measuring tape across the top of the board: unfinished work only,
    bucketed as late / each of the next seven days / later. Each bucket links
    to its first order on the board (see board.html for the matching ids)."""
    work = [r for r in rows if r["status"] == "not_done"]
    marks = [{"key": "late", "label": "Late", "count": sum(1 for r in work if r["overdue"]),
              "late": True}]
    for d in range(TAPE_DAYS):
        day = today + timedelta(days=d)
        marks.append({
            "key": f"d{d}",
            "label": "Today" if d == 0 else day.strftime("%a"),
            "date": day.day,
            "count": sum(1 for r in work if r["days_left"] == d),
            "today": d == 0,
        })
    marks.append({"key": "later", "label": "Later",
                  "count": sum(1 for r in work if r["days_left"] >= TAPE_DAYS)})
    return marks


def tape_key(r) -> str | None:
    """Which tape bucket a board row belongs to; None for finished work."""
    if r["status"] != "not_done":
        return None
    if r["overdue"]:
        return "late"
    return f"d{r['days_left']}" if r["days_left"] < TAPE_DAYS else "later"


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
    # the first row of each bucket carries the id its tape mark jumps to
    anchors, seen = {}, set()
    for r in rows:
        k = tape_key(r)
        if k and k not in seen:
            anchors[r["id"]] = k
            seen.add(k)
    away = await db.fetch("select * from off_site_now")
    # Counted, not fetched: the pictures load only when she taps the row's button.
    photos = {r["id"]: r["n"] for r in await db.fetch(
        """select o.id,
                  (select count(*) from received_items r
                    where r.order_id = o.id and r.photo_key is not null)
                + (select count(*) from measurement_slips s
                    where s.order_id = o.id) as n
           from orders o where o.id = any($1::uuid[])""",
        [r["id"] for r in rows],
    )}
    today = date.today()
    return templates.TemplateResponse(
        "board.html",
        {"request": request, "orders": rows, "counts": counts, "away": away,
         "today": today, "who": who, "tape": tape(rows, today), "anchors": anchors,
         "photos": photos},
    )
