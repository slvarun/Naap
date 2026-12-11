"""The cutting master.

Sees: what needs cutting, the measurement slip, who it is assigned to, and
one order in full through the cutting_order view (005).
Does not see: money, phone numbers, surnames, the customer list, or the
owner's edit notes (they can name money and phone numbers).

    screen.py   his list, in four places: To cut, To assign, Away, Stitching
    order.py    one order in full, without money
    actions.py  mark cut, give to a tailor
"""
from fastapi import APIRouter

from . import actions, order, screen

router = APIRouter()
for part in (screen, order, actions):
    router.include_router(part.router)
