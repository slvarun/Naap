"""The measuring tape across the top of In work, and In work's day headings."""
from datetime import date, timedelta

TAPE_DAYS = 7  # today and the six days after it


def tape(work, today: date) -> list[dict]:
    """Bucketed as late / each of the next seven days / later. Each mark
    links to its day's heading."""
    marks = [{"key": "late", "label": "Late", "count": sum(1 for r in work if r["overdue"]),
              "late": True}]
    for d in range(TAPE_DAYS):
        day = today + timedelta(days=d)
        marks.append({
            "key": f"d{d}",
            "label": "Today" if d == 0 else day.strftime("%a"),
            "date": day.day,
            "count": sum(1 for r in work if not r["overdue"] and r["days_left"] == d),
            "today": d == 0,
        })
    marks.append({"key": "later", "label": "Later",
                  "count": sum(1 for r in work if r["days_left"] >= TAPE_DAYS)})
    return marks


def tape_key(r) -> str:
    """Which tape mark (and day heading) an unfinished order belongs to."""
    if r["overdue"]:
        return "late"
    return f"d{r['days_left']}" if r["days_left"] < TAPE_DAYS else "later"


def day_groups(work, today: date) -> list[dict]:
    """In work, under one heading per tape mark that has orders, in tape order."""
    groups: dict[str, dict] = {}
    for r in work:
        k = tape_key(r)
        if k not in groups:
            if k == "late":
                title = "Late"
            elif k == "later":
                title = "Later"
            else:
                d = int(k[1:])
                day = today + timedelta(days=d)
                title = ("Today" if d == 0 else "Tomorrow" if d == 1 else day.strftime("%A")) \
                    + day.strftime(", %d %b").replace(" 0", " ")
            groups[k] = {"key": k, "title": title, "rows": [], "late": k == "late"}
        groups[k]["rows"].append(r)
    order = ["late", *(f"d{d}" for d in range(TAPE_DAYS)), "later"]
    return [groups[k] for k in order if k in groups]
