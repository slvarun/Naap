-- Workers and the cutting master can now move status themselves.
-- The cutting master also works from his own place, so garments physically
-- leave the shop: the owner has to be able to answer "where is it" when a
-- customer walks in, and "with Suresh" is not the same as "at Suresh's place".

alter table orders add column if not exists off_site boolean not null default false;
alter table orders add column if not exists off_site_since timestamptz;

create index if not exists orders_offsite_idx on orders (off_site)
    where off_site and status <> 'collected';

-- rebuilt so both queues carry the off-site flag
drop view if exists worker_queue;
create view worker_queue as
select
    o.id, o.order_no, o.garments, o.promised_date, o.assigned_to,
    o.cut_at is not null as is_cut,
    o.off_site,
    o.status,
    (o.promised_date - current_date) as days_left,
    (o.promised_date < current_date) as overdue
from orders o
where o.status <> 'collected';

drop view if exists cutting_queue;
create view cutting_queue as
select
    o.id, o.order_no, o.garments, o.promised_date, o.customer_id,
    split_part(c.name, ' ', 1) as customer_first_name,
    o.cut_at is not null as is_cut,
    o.off_site, o.status,
    o.assigned_to,
    (o.promised_date - current_date) as days_left,
    (o.promised_date < current_date) as overdue
from orders o
join customers c on c.id = o.customer_id
where o.status = 'not_done';

-- off-site items that have been out a long time: the owner's blind spot
drop view if exists off_site_now;
create view off_site_now as
select o.order_no, o.garments, s.name as with_whom,
       o.off_site_since,
       (current_date - o.off_site_since::date) as days_out,
       o.promised_date
from orders o
left join staff s on s.id = o.assigned_to
where o.off_site and o.status <> 'collected'
order by o.off_site_since asc;
