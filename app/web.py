"""Templates and static files, with paths that work from any directory."""
import pathlib
from datetime import datetime, timedelta, timezone

from fastapi.templating import Jinja2Templates

HERE = pathlib.Path(__file__).resolve().parent
STATIC_DIR = HERE / "static"
TEMPLATE_DIR = HERE / "templates"

# India has no daylight saving, so a fixed offset is exact and needs no
# timezone database (which Windows does not ship).
IST = timezone(timedelta(hours=5, minutes=30), "IST")

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))


def clock(ts: datetime | None) -> str:
    """'08 Dec, 4:05 PM' in shop time.

    asyncpg hands back timestamptz in UTC; shown raw, a change made at 4pm
    would read 10:30am. And strftime's '%-I' is glibc-only — Windows rejects it.
    """
    if ts is None:
        return ""
    if ts.tzinfo is not None:
        ts = ts.astimezone(IST)
    hour = ts.strftime("%I").lstrip("0")
    return ts.strftime(f"%d %b, {hour}:%M %p")


templates.env.filters["clock"] = clock
