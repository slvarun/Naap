"""Templates and static files, with paths that work from any directory."""
import mimetypes
import pathlib
from datetime import datetime, timedelta, timezone

from fastapi.templating import Jinja2Templates

from . import config
from .auth import session_of

HERE = pathlib.Path(__file__).resolve().parent
STATIC_DIR = HERE / "static"
TEMPLATE_DIR = HERE / "templates"

# Windows' type table has no .woff2, so the font went out as text/plain.
mimetypes.add_type("font/woff2", ".woff2")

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


def shop_today():
    """Today in the shop. Not date.today() (the server's clock may be UTC,
    as Render's is) and not the database's current_date (UTC on Supabase):
    from midnight to 5:30am IST both still say yesterday."""
    return datetime.now(IST).date()


def shop_day(ts: datetime | None):
    """The shop's calendar day a moment fell on."""
    if ts is None:
        return None
    return (ts.astimezone(IST) if ts.tzinfo is not None else ts).date()


def rupees(v) -> str:
    """₹1,250: whole rupees, as she writes them."""
    return "₹{:,.0f}".format(v or 0)


templates.env.filters["clock"] = clock
templates.env.filters["rupees"] = rupees
templates.env.filters["shop_day"] = shop_day
# base.html shows the menu for whoever is signed in. Routes used to have to
# pass `who` for the menu to appear, and most owner pages did not.
templates.env.globals["session_of"] = session_of
templates.env.globals["shop_name"] = config.SHOP_NAME
