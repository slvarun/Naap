"""Small pure functions: phone numbers, money, dates."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation


def normalise_phone(p: str) -> str:
    """Strip to the last 10 digits. Stops the same customer appearing three times."""
    digits = "".join(ch for ch in p if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def wa_number(p: str) -> str:
    d = normalise_phone(p)
    return "91" + d if len(d) == 10 else d


def money(v: str) -> Decimal:
    """numeric columns want Decimal, not float. Money is never a float."""
    try:
        return Decimal(str(v).replace(",", "").replace("₹", "").strip() or "0")
    except (InvalidOperation, ValueError):
        return Decimal("0")


def as_date(v: str) -> date:
    """asyncpg binds by Python type: a date column needs a date object."""
    return date.fromisoformat(str(v).strip())


def stale(slips) -> bool:
    """Measurements older than a year are flagged, never silently trusted."""
    if not slips:
        return False
    return (date.today() - slips[0]["taken_on"]).days > 365


_ORDER_NO = re.compile(r"^\s*#?\s*(b)?\s*-?\s*(\d+)\s*$", re.IGNORECASE)


def order_no_in(q: str) -> tuple[str | None, bool]:
    """What the find box was given, if it is an order number: ("B-24", only).
    "B-24", "b24", "#24" or "24" are that order and nothing else (only=True).
    Four or more bare digits may also be part of a phone number, so the order
    is put first but other matches still count (only=False)."""
    m = _ORDER_NO.match(q or "")
    if not m:
        return None, False
    digits = m.group(2).lstrip("0") or "0"
    return f"B-{digits}", bool(m.group(1)) or q.strip().startswith("#") or len(m.group(2)) < 4
