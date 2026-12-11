"""Small things every part of an order's routes needs."""
from fastapi import HTTPException

from ... import db


def order_page(who: dict, oid: str) -> str:
    """The owner's full order page, or the cutting master's (no money)."""
    return f"/orders/{oid}" if who["role"] == "owner" else f"/cutting/orders/{oid}"


async def order_with_customer(oid: str):
    """The order plus who it is for and what is still owed. Owner screens only."""
    return await db.fetchrow(
        """
        select o.*, c.name as customer_name, c.phone as customer_phone,
               coalesce(o.total_amount,0) - o.advance_paid as balance
        from orders o join customers c on c.id = o.customer_id
        where o.id = $1
        """,
        oid,
    )


async def order_for_edit(oid: str):
    """The order, who it is for, and how many other orders that person has.
    Owner only. 404 when there is no such order."""
    o = await db.fetchrow(
        """select o.*, c.name as customer_name, c.phone as customer_phone,
                  (select count(*) from orders x where x.customer_id = o.customer_id
                    and x.id <> o.id) as other_orders
           from orders o join customers c on c.id = o.customer_id where o.id = $1""",
        oid,
    )
    if not o:
        raise HTTPException(404, "No such order")
    return o
