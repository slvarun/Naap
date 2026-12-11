"""One order: everything that can be seen or done to it after it is taken.

    detail.py   the owner's order page
    photos.py   every photo of one order, for the board's viewer
    actions.py  quick changes: status, tailor, payment, given back
    notes.py    notes and photos from the owner or the cutting master
    edit.py     the Edit order page and its save (edit_save.py does the work)
    delete.py   deleting an order taken by mistake
    alteration.py  a garment brought back: a new order linked to the old one (007)
"""
from fastapi import APIRouter

from . import actions, alteration, delete, detail, edit, notes, photos
from .common import order_page, order_with_customer
from .notes import notes_for

router = APIRouter()
for part in (detail, photos, actions, edit, notes, delete, alteration):
    router.include_router(part.router)

__all__ = ["router", "order_page", "order_with_customer", "notes_for"]
