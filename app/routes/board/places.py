"""The board is the shop's four places. A garment is always in one of them:
being worked on, on the ready rail, away at someone's place, or handed over.
"Away" overlaps the first two on purpose: an order at the cutting master's
is still due on its date, so it stays under In work as well."""
from datetime import date, timedelta

from ...web import shop_day

PLACES = [
    ("work", "In work"),
    ("ready", "Ready"),
    ("away", "Away"),
    ("collected", "Collected"),
]
COLLECTED_DAYS = 30  # how far back Collected looks; older ones are on each customer's page


def sort_out(live):
    """Unfinished orders into (work, ready, away). Ready: longest waiting
    first. Away: longest out first."""
    work = [r for r in live if r["status"] == "not_done"]
    ready = sorted((r for r in live if r["status"] == "done"),
                   key=lambda r: (r["ready_at"] is None, r["ready_at"] or 0))
    away = sorted((r for r in live if r["off_site"]),
                  key=lambda r: (r["off_site_since"] is None, r["off_site_since"] or 0))
    return work, ready, away


def by_person(away) -> list:
    """Away, grouped by who has it: [(name, [orders])]."""
    people: dict[str, list] = {}
    for r in away:
        people.setdefault(r["staff_name"] or r["with_whom"] or "Someone", []).append(r)
    return list(people.items())


def alerts(work, ready, away, collected, today: date) -> dict:
    """What needs looking at in each place, said under its count, as (short,
    for the phone's strip of four; long, for the sidebar). Computed here,
    never stored, like overdue itself."""
    week_ago = today - timedelta(days=7)
    late = sum(1 for r in work if r["overdue"])
    waiting = sum(1 for r in ready if r["ready_at"] and shop_day(r["ready_at"]) < week_ago)
    long_out = sum(1 for r in away if r["off_site_since"] and shop_day(r["off_site_since"]) < week_ago)
    unpaid = sum(1 for r in collected if r["balance"] and r["balance"] > 0)
    return {
        "work": (f"{late} late", f"{late} late") if late else None,
        "ready": (f"{waiting} week+", f"{waiting} waiting over a week") if waiting else None,
        "away": (f"{long_out} week+", f"{long_out} out over a week") if long_out else None,
        "collected": (f"{unpaid} unpaid", f"{unpaid} not fully paid") if unpaid else None,
    }
