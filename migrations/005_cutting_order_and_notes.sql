-- 005: the cutting master opens one order; anyone at the counter or cutting
-- table can leave a note or photo on it.
-- Idempotent: safe to run twice. Run in the Supabase SQL editor before
-- deploying the code that uses these.

-- ---------------------------------------------------------------
-- Notes on an order: a line of text, a photo, or both. Who wrote it is
-- kept as a name, so it still reads right if they leave the shop.
-- Kept for the order, never counted per person (see CLAUDE.md: nothing
-- measures tailor productivity).
-- ---------------------------------------------------------------
create table if not exists order_notes (
    id          uuid primary key default gen_random_uuid(),
    order_id    uuid        not null references orders (id) on delete cascade,
    body        text,
    photo_key   text,
    by_name     text        not null,
    created_at  timestamptz not null default now(),
    constraint order_notes_says_something check (
        coalesce(btrim(body), '') <> '' or photo_key is not null)
);
create index if not exists order_notes_order_idx on order_notes (order_id, created_at);

-- ---------------------------------------------------------------
-- One order as the cutting master may see it. No money columns at all
-- (total, paid, payment), no phone, first name only: the screen built on
-- this cannot show what it never selects.
-- Dropped and recreated, never "create or replace": that cannot insert a
-- column mid-list.
-- ---------------------------------------------------------------
drop view if exists cutting_order;
create view cutting_order as
select
    o.id, o.order_no, o.customer_id,
    split_part(c.name, ' ', 1) as customer_first_name,
    o.garments, o.fabric, o.promised_date, o.trial_date,
    o.status, o.with_whom, o.assigned_to,
    o.cut_at, o.off_site, o.off_site_since, o.created_at,
    (o.promised_date - current_date) as days_left,
    (o.promised_date < current_date and o.status = 'not_done') as overdue
from orders o
join customers c on c.id = o.customer_id;
