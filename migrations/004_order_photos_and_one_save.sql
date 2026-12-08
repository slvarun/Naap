-- 004: each slip belongs to the order it was taken with; one save per form.
-- Idempotent: safe to run twice. Run in the Supabase SQL editor before
-- deploying the code that uses these columns.

-- ---------------------------------------------------------------
-- A measurement slip is the customer's, but it was taken for one order.
-- Without this, every order of a repeat customer showed every slip they
-- ever had, as if it belonged to that order. A slip added from the
-- customer's page has no order (null). Deleting an order keeps its slip on
-- the customer's file.
-- ---------------------------------------------------------------
alter table measurement_slips
    add column if not exists order_id uuid references orders (id) on delete set null;
create index if not exists measurement_slips_order_idx on measurement_slips (order_id);

-- Slips taken before this column existed: intake saves the slip seconds
-- after its order, so the same customer's order created just before it,
-- within five minutes, is the one it was taken with. Anything else stays
-- on the file with no order.
update measurement_slips s
   set order_id = (
       select o.id from orders o
        where o.customer_id = s.customer_id
          and o.created_at <= s.created_at
          and s.created_at - o.created_at < interval '5 minutes'
        order by o.created_at desc
        limit 1)
 where s.order_id is null;

-- ---------------------------------------------------------------
-- One order per new-order form, however many times Save is tapped.
-- The form carries a random token; a second save with the same token finds
-- the first order instead of making another.
-- ---------------------------------------------------------------
alter table orders add column if not exists intake_token uuid;
create unique index if not exists orders_intake_token_idx on orders (intake_token);
