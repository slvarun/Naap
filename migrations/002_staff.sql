-- Three kinds of user. Deliberately not a general permissions system:
-- it is one shop, the roles are fixed, and a permissions matrix would be
-- more code to maintain than the business has complexity.

do $$ begin
    create type staff_role as enum ('owner', 'cutting_master', 'worker');
exception when duplicate_object then null; end $$;

create table if not exists staff (
    id          uuid primary key default gen_random_uuid(),
    name        text        not null,
    role        staff_role  not null default 'worker',
    pin_hash    text        not null,        -- 4-6 digit PIN, hashed. Not a password:
                                             -- nobody on a shop floor manages passwords.
    active      boolean     not null default true,
    created_at  timestamptz not null default now()
);

create unique index if not exists staff_name_active_idx on staff (lower(name)) where active;

-- Assignment becomes a real reference rather than free text, so a worker's
-- own screen can be scoped to them. with_whom is kept and backfilled so
-- nothing already recorded is lost.
alter table orders add column if not exists assigned_to uuid references staff (id);

-- "Cut" is a property of the order, not a stage. The board still shows
-- three statuses; the cutting master's screen reads this column.
alter table orders add column if not exists cut_at timestamptz;
alter table orders add column if not exists cut_by uuid references staff (id);

-- who actually made each change
alter table status_log add column if not exists by_staff uuid references staff (id);

create index if not exists orders_assigned_idx on orders (assigned_to)
    where status = 'not_done';
create index if not exists orders_uncut_idx on orders (promised_date)
    where cut_at is null and status = 'not_done';

-- Backfill: every distinct with_whom becomes a worker, PIN unset until the
-- owner sets one (pin_hash 'x' can never match a real hash).
insert into staff (name, role, pin_hash)
select distinct with_whom, 'worker'::staff_role, 'x'
from orders
where with_whom is not null and btrim(with_whom) <> ''
on conflict do nothing;

update orders o set assigned_to = s.id
from staff s
where lower(s.name) = lower(o.with_whom) and o.assigned_to is null;

-- What a worker is allowed to see: their own work, the garment, the date.
-- No customer name, no phone, no money. If a tailor leaves, the customer
-- list does not leave with them.
create or replace view worker_queue as
select
    o.id, o.order_no, o.garments, o.promised_date, o.assigned_to,
    o.cut_at is not null as is_cut,
    (o.promised_date - current_date) as days_left,
    (o.promised_date < current_date) as overdue
from orders o
where o.status = 'not_done';

-- The cutting master's queue: what still needs cutting, soonest first.
-- First name only, so a slip can be matched to a person without handing
-- over the customer list.
create or replace view cutting_queue as
select
    o.id, o.order_no, o.garments, o.promised_date, o.customer_id,
    split_part(c.name, ' ', 1) as customer_first_name,
    o.cut_at is not null as is_cut,
    o.assigned_to,
    (o.promised_date - current_date) as days_left,
    (o.promised_date < current_date) as overdue
from orders o
join customers c on c.id = o.customer_id
where o.status = 'not_done';
