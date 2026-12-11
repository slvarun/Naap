"""The smoke test's sections, run in order by tests/smoke_test.py.

Each module has run(c, check, s): c is the signed-in TestClient, check the
Checks, s what earlier sections found that later ones need (an order's id,
the customer picked, ...). They share one database, so their order matters.
"""
