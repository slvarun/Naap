"""The board is the shop's three places. A garment is always in one of them:
being worked on, on the ready rail, or handed over."""
from datetime import date, timedelta

from ...web import shop_day

PLACES = [
    ("work", "In work"),
    ("ready", "Ready"),
    ("collected", "Collected"),
]
COLLECTED_DAYS = 30  # how far back Collected looks; older ones are on each customer's page


def sort_out(live):
    """Unfinished orders into (work, ready). Ready: longest waiting first."""
    work = [r for r in live if r["status"] == "not_done"]
    ready = sorted((r for r in live if r["status"] == "done"),
                   key=lambda r: (r["ready_at"] is None, r["ready_at"] or 0))
    return work, ready


def alerts(work, ready, collected, today: date) -> dict:
    """What needs looking at in each place, said under its count, as (short,
    for the phone's strip of three; long, for the sidebar). Computed here,
    never stored, like overdue itself."""
    week_ago = today - timedelta(days=7)
    late = sum(1 for r in work if r["overdue"])
    waiting = sum(1 for r in ready if r["ready_at"] and shop_day(r["ready_at"]) < week_ago)
    unpaid = sum(1 for r in collected if r["balance"] and r["balance"] > 0)
    return {
        "work": (f"{late} late", f"{late} late") if late else None,
        "ready": (f"{waiting} week+", f"{waiting} waiting over a week") if waiting else None,
        "collected": (f"{unpaid} unpaid", f"{unpaid} not fully paid") if unpaid else None,
    }
