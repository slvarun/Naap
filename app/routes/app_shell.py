"""What makes the app installable on a phone: the service worker (at the
root, so it covers every page), the page it shows offline, and the favicon.
Public: none of it holds anything about the shop."""
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse

from ..web import STATIC_DIR, templates

router = APIRouter()


@router.get("/sw.js", include_in_schema=False)
async def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@router.get("/offline", response_class=HTMLResponse, include_in_schema=False)
async def offline(request: Request):
    return templates.TemplateResponse("offline.html", {"request": request})


@router.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(STATIC_DIR / "icons" / "icon-192.png", media_type="image/png",
                        headers={"Cache-Control": "public, max-age=604800"})
