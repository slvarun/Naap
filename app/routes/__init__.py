"""One module per area of the shop. Each route scopes itself with
require(request, *ROLES); perm_test checks them by URL."""
from . import (app_shell, board, customers, cutting, health, intake, join, login,
               messages, orders, outstanding, staff, stitching, worker)

routers = [
    login.router,
    join.router,  # staff sign in with a link, not a PIN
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
    app_shell.router,  # service worker, offline page, favicon
]
