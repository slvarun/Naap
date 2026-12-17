"""Banarasi Threads — order tracker.

Design rules this code follows, from the spec:
  * Three statuses only, set by hand. Overdue and due_soon are computed.
  * Payment moves independently of status. Collected does not mean paid.
  * Measurements are photographs. Nothing is extracted into fields.
  * Nothing is ever auto-sent to a customer. She sends, from her own WhatsApp.

Layout:
  config.py   environment         auth.py     sessions, require()
  db.py       Postgres pool       storage.py  private photo bucket
  helpers.py  phone/money/dates   web.py      templates, static, filters
  links.py    staff sign-in links
  routes/     one module per area of the shop
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import config, db
from .auth import resolve_session
from .routes import routers
from .web import STATIC_DIR


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if config.LAN_TESTING:
        print("WARNING: LAN_TESTING=1 - sign-in works over plain http on this "
              "Wi-Fi. For testing on a phone only; never set it on Render.", flush=True)
    await db.connect()
    try:
        yield
    finally:
        await db.disconnect()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
for r in routers:
    app.include_router(r)


@app.middleware("http")
async def who_is_asking(request: Request, call_next):
    """Resolve the session against the database once per request, so every
    route and template sees the person's current role and status."""
    request.state.who = None
    if not request.url.path.startswith(("/static/", "/healthz", "/sw.js", "/offline", "/favicon")):
        request.state.who = await resolve_session(request)
    return await call_next(request)


@app.exception_handler(HTTPException)
async def redirect_on_303(request: Request, exc: HTTPException):
    """require() raises 303s; turn them into real redirects."""
    if exc.status_code == 303 and exc.headers and "Location" in exc.headers:
        return RedirectResponse(exc.headers["Location"], status_code=303)
    return HTMLResponse(f"<p>{exc.detail}</p>", status_code=exc.status_code)
