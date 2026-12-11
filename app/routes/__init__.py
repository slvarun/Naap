"""One module per area of the shop. Each route scopes itself with
require(request, *ROLES); perm_test checks them by URL."""
from . import (board, customers, cutting, health, intake, login, messages,
               orders, outstanding, staff, stitching, worker)

routers = [
    login.router,
    board.router,
    intake.router,
    orders.router,  # one order: detail, actions, notes, edit, delete
    messages.router,
    customers.router,
    outstanding.router,
    cutting.router,
    stitching.router,
    worker.router,
    staff.router,
    health.router,
]
