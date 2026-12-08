"""One module per area of the shop. Each route scopes itself with
require(request, *ROLES); perm_test checks them by URL."""
from . import (board, customers, cutting, health, intake, login, messages,
               order_edit, orders, outstanding, staff, worker)

routers = [
    login.router,
    board.router,
    intake.router,
    orders.router,
    order_edit.router,
    messages.router,
    customers.router,
    outstanding.router,
    cutting.router,
    worker.router,
    staff.router,
    health.router,
]
