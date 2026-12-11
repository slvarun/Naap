"""End-to-end smoke test against a real Postgres. No mocks for the DB.

    python -m tests.smoke_test

Starts from an empty test database every run (see tests/common.py). The
checks are in tests/smoke/, one module per part of the shop, run in order.
"""
from tests.common import Checks, prepare

prepare(app_password="test123", session_secret="x" * 40)

from types import SimpleNamespace  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from tests.smoke import (alterations, board_photos, customers, delete,  # noqa: E402
                         edit, notes, orders, photos, twice)
from tests.smoke.fake_storage import fake_storage  # noqa: E402

check = Checks()
s = SimpleNamespace()  # what one section hands to the next

with TestClient(app, base_url="https://testserver") as c:
    for section in (orders, customers, board_photos):
        section.run(c, check, s)
    with fake_storage():
        for section in (photos, twice, edit, notes, delete, alterations):
            section.run(c, check, s)

    print("\nhealth")
    r = c.get("/healthz")
    j = r.json()
    check("healthz talks to the database", j.get("db") == "ok")
    check("healthz also reports storage", "storage" in j)

check.finish()
