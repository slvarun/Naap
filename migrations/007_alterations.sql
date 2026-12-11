-- ---------------------------------------------------------------
-- 007: an alteration is a new order, linked to the one it alters.
--
-- A garment that comes back after it was collected gets its own order:
-- its own date, its own price, its own History. The old order stays exactly
-- as it was, collected and paid as it was. alteration_of names the old one.
-- Whether it needs cutting is chosen when it is taken: when not, it is
-- marked cut at once and goes straight to the tailors.
--
-- Both views gain the column at the END, which `create or replace view`
-- allows (it cannot insert one mid-list). Nothing else in them changes:
-- worker_queue still has no customer and no money; cutting_order still has
-- no money, no phone and only the first name. Safe to run more than once.
-- ---------------------------------------------------------------
alter table orders add column if not exists alteration_of uuid
    references orders (id) on delete set null;
create index if not exists orders_alteration_of_idx on orders (alteration_of);

create or replace view worker_queue as
select
    o.id, o.order_no, o.garments, o.promised_date, o.assigned_to,
    o.cut_at is not null as is_cut,
    o.off_site,
    o.status,
    (o.promised_date - current_date) as days_left,
    (o.promised_date < current_date) as overdue,
    o.alteration_of is not null as is_alteration
from orders o
where o.status <> 'collected';

create or replace view cutting_order as
select
    o.id, o.order_no, o.customer_id,
    split_part(c.name, ' ', 1) as customer_first_name,
    o.garments, o.fabric, o.promised_date, o.trial_date,
    o.status, o.with_whom, o.assigned_to,
    o.cut_at, o.off_site, o.off_site_since, o.created_at,
    (o.promised_date - current_date) as days_left,
    (o.promised_date < current_date and o.status = 'not_done') as overdue,
    o.alteration_of
from orders o
join customers c on c.id = o.customer_id;
