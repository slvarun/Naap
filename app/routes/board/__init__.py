"""The owner's live board, and the one entry point that sends each role home.

    places.py   the four places, how orders sort into them, their alerts
    tape.py     the tape across In work, and its day headings
    queries.py  what the board reads from the database, and the find box
"""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ...auth import ANY_ROLE, require
from ...web import shop_today, templates
from . import queries
from .places import COLLECTED_DAYS, PLACES, alerts, by_person, sort_out
from .tape import day_groups, tape

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def home(request: Request, v: str = "work", q: str = ""):
    """One entry point, three destinations."""
    who = require(request, *ANY_ROLE)
    if who["role"] == "cutting_master":
        return RedirectResponse("/cutting", status_code=303)
    if who["role"] == "worker":
        return RedirectResponse("/mine", status_code=303)
    return await board(request, who, v, q)


async def board(request: Request, who: dict, v: str, q: str):
    view = v if v in dict(PLACES) else "work"
    today = shop_today()
    work, ready, away = sort_out(await queries.unfinished(today))
    collected = await queries.collected(COLLECTED_DAYS)

    ctx = {"request": request, "who": who, "view": view, "places": PLACES,
           "counts": {"work": len(work), "ready": len(ready), "away": len(away),
                      "collected": len(collected)},
           "alerts": alerts(work, ready, away, collected, today),
           "q": q.strip(), "today": today, "collected_days": COLLECTED_DAYS}
    if ctx["q"]:
        rows = await queries.find(ctx["q"], today)
        ctx.update(view="find", found=rows)
    elif view == "work":
        ctx.update(tape=tape(work, today), groups=day_groups(work, today))
        rows = work
    elif view == "ready":
        ctx.update(ready=ready)
        rows = ready
    elif view == "away":
        ctx.update(people=by_person(away))
        rows = away
    else:
        ctx.update(collected=collected)
        rows = collected
    ctx["photos"] = await queries.photo_counts([r["id"] for r in rows])
    return templates.TemplateResponse("board.html", ctx)
