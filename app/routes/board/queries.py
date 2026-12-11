"""What the board reads from the database.

Not live_orders: that view was made with o.* in 001, and Postgres fixes a
view's columns when it is created, so it has never had assigned_to. The same
computed columns, from the table. `today` is the
shop's day (IST), never the database's current_date (UTC).
"""
import re
from datetime import date

from ... import db
from ...helpers import order_no_in
from ..customers import _like


async def unfinished(today: date):
    """Every order not yet collected: In work and Ready come from these."""
    return await db.fetch(
        """select o.*, c.name as customer_name, s.name as staff_name,
                  (o.promised_date - $1::date) as days_left,
                  (o.status = 'not_done' and o.promised_date < $1::date) as overdue,
                  (o.status = 'not_done' and o.promised_date between $1::date
                       and $1::date + 2) as due_soon,
                  coalesce(o.total_amount, 0) - o.advance_paid as balance,
                  (select count(*) from received_items r where r.order_id = o.id
                    and r.to_return and r.returned_at is null) as items_to_return,
                  (select max(l.at) from status_log l
                    where l.order_id = o.id and l.to_status = 'done') as ready_at
           from orders o join customers c on c.id = o.customer_id
           left join staff s on s.id = o.assigned_to
           where o.status <> 'collected'
           order by overdue desc, o.promised_date asc, o.order_no""",
        today,
    )


async def collected(days: int):
    """Orders handed over in the last `days` days, newest first."""
    return await db.fetch(
        """select * from (
              select o.*, c.name as customer_name,
                     coalesce(o.total_amount, 0) - o.advance_paid as balance,
                     -- handed over with something of theirs still here: worth seeing
                     (select count(*) from received_items r where r.order_id = o.id
                       and r.to_return and r.returned_at is null) as items_to_return,
                     false as overdue, false as due_soon,
                     0 as days_left,
                     coalesce((select max(l.at) from status_log l
                                where l.order_id = o.id and l.to_status = 'collected'),
                              o.updated_at) as collected_at
              from orders o join customers c on c.id = o.customer_id
              where o.status = 'collected') x
            where collected_at >= now() - make_interval(days => $1)
            order by collected_at desc""",
        days,
    )


async def find(q: str, today: date):
    """Any order, in any place, by its number, the customer's name or phone,
    or what is being made. An order number finds that order (first, or alone:
    see order_no_in). Then newest promise first; finished ones last."""
    t = q.strip()
    no, only = order_no_in(t)
    digits = re.sub(r"\D", "", t)
    like = f"%{_like(t)}%"
    if only:
        like, digits = "", ""  # nothing but the exact number below
    return await db.fetch(
        """
        select o.id, o.order_no, o.garments, o.status, o.with_whom,
               c.name as customer_name,
               (o.promised_date - $3::date) as days_left,
               (o.status = 'not_done' and o.promised_date < $3::date) as overdue,
               (o.status = 'not_done' and o.promised_date between $3::date
                    and $3::date + 2) as due_soon,
               0 as items_to_return
        from orders o join customers c on c.id = o.customer_id
        where upper(o.order_no) = $4
           or ($1 <> '' and (o.order_no ilike $1 or c.name ilike $1 or o.garments ilike $1))
           or (length($2) >= 4 and c.phone like '%' || $2 || '%')
        order by (upper(o.order_no) = $4) desc, (o.status = 'collected'), o.promised_date desc
        limit 40
        """,
        like, digits, today, no or ""
    )


async def photo_counts(ids) -> dict:
    """How many photos each order has. Counted, not fetched: the pictures load
    only when she taps the row's button."""
    if not ids:
        return {}
    return {r["id"]: r["n"] for r in await db.fetch(
        """select o.id,
                  (select count(*) from received_item_photos p
                    join received_items r on r.id = p.item_id where r.order_id = o.id)
                + (select count(*) from measurement_slips s
                    where s.order_id = o.id)
                + (select count(*) from order_note_photos p
                    join order_notes n on n.id = p.note_id where n.order_id = o.id) as n
           from orders o where o.id = any($1::uuid[])""",
        list(ids),
    )}
