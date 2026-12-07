-- Banarasi Threads order tracker — initial schema
-- Postgres 15+. Run this in the Supabase SQL editor.

create extension if not exists "pgcrypto";

-- ---------------------------------------------------------------
-- customers
-- phone is NOT unique: a mother and daughter often share one number,
-- so identity is (name, phone).
-- ---------------------------------------------------------------
create table customers (
    id            uuid primary key default gen_random_uuid(),
    name          text        not null,
    phone         text        not null,
    notes         text,
    created_at    timestamptz not null default now()
);

create index customers_phone_idx on customers (phone);
create index customers_name_idx  on customers (lower(name));

-- ---------------------------------------------------------------
-- measurement slips
-- The photograph IS the record. Her handwriting is the source of truth.
-- Nothing is extracted into fields. source records where it came from,
-- because measurements copied off a sample garment carry that
-- garment's fit built into them.
-- ---------------------------------------------------------------
create type measurement_source as enum ('customer', 'on_file', 'sample_garment');

create table measurement_slips (
    id            uuid primary key default gen_random_uuid(),
    customer_id   uuid        not null references customers (id) on delete cascade,
    photo_key     text        not null,          -- object key in the private bucket
    source        measurement_source not null default 'customer',
    note          text,                          -- "from sample blouse"
    taken_on      date        not null default current_date,
    created_at    timestamptz not null default now()
);

create index measurement_slips_customer_idx
    on measurement_slips (customer_id, taken_on desc);

-- ---------------------------------------------------------------
-- orders
-- Three statuses, set by hand. Overdue and due_soon are never stored;
-- they are derived from promised_date in the live_orders view below.
-- Payment moves independently of status: collected does not imply paid.
-- ---------------------------------------------------------------
create type order_status  as enum ('not_done', 'done', 'collected');
create type payment_state as enum ('unpaid', 'part_paid', 'settled');
create type fabric_source as enum ('customer', 'shop', 'both');

create table orders (
    id             uuid primary key default gen_random_uuid(),
    order_no       text        not null unique,   -- short and speakable: B-241
    customer_id    uuid        not null references customers (id),
    garments       text        not null,          -- in her words. NOT 'items':
                                                  -- that collides with Record.items()
    fabric         fabric_source not null default 'customer',
    promised_date  date        not null,
    trial_date     date,
    status         order_status  not null default 'not_done',
    payment        payment_state not null default 'unpaid',
    advance_paid   numeric(10,2) not null default 0,
    total_amount   numeric(10,2),                 -- null until she sets it
    with_whom      text,                          -- a label, not a status
    ready_notified_at timestamptz,                -- so a re-done order is not messaged twice
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);

create index orders_status_idx   on orders (status, promised_date);
create index orders_customer_idx on orders (customer_id, created_at desc);
create index orders_payment_idx  on orders (payment) where payment <> 'settled';

-- ---------------------------------------------------------------
-- items received from the customer
-- Their property, sitting in the shop. A reference garment is worse to
-- lose than fabric: a blouse that already fits cannot be replaced.
-- ---------------------------------------------------------------
create table received_items (
    id            uuid primary key default gen_random_uuid(),
    order_id      uuid        not null references orders (id) on delete cascade,
    kind          text        not null,           -- 'fabric', 'reference garment', 'dupatta', 'falls'
    photo_key     text,
    to_return     boolean     not null default true,
    returned_at   timestamptz,
    created_at    timestamptz not null default now()
);

create index received_items_order_idx on received_items (order_id);
create index received_items_pending_idx
    on received_items (order_id) where to_return and returned_at is null;

-- ---------------------------------------------------------------
-- status log — append only, never edited
-- This is what makes the system trustworthy rather than merely useful,
-- and it is where the before/after numbers come from later.
-- Reversals (done -> not_done for an alteration) are recorded, not hidden.
-- ---------------------------------------------------------------
create table status_log (
    id            bigserial primary key,
    order_id      uuid        not null references orders (id) on delete cascade,
    from_status   order_status,
    to_status     order_status not null,
    with_whom     text,
    note          text,
    source        text        not null default 'tap',   -- 'tap' | 'voice'
    at            timestamptz not null default now()
);

create index status_log_order_idx on status_log (order_id, at);

-- ---------------------------------------------------------------
-- keep updated_at honest, and log every status change automatically
-- ---------------------------------------------------------------
create or replace function orders_touch() returns trigger
language plpgsql as $$
begin
    new.updated_at := now();
    return new;
end $$;

create trigger orders_touch_trg
    before update on orders
    for each row execute function orders_touch();

create or replace function orders_log_status() returns trigger
language plpgsql as $$
begin
    if new.status is distinct from old.status then
        insert into status_log (order_id, from_status, to_status, with_whom)
        values (new.id, old.status, new.status, new.with_whom);
    end if;
    return new;
end $$;

create trigger orders_log_status_trg
    after update on orders
    for each row execute function orders_log_status();

-- ---------------------------------------------------------------
-- the live board
-- Overdue and due_soon are computed here so no screen has to work them
-- out, and so nobody can ever type them wrong.
-- ---------------------------------------------------------------
create view live_orders as
select
    o.*,
    c.name  as customer_name,
    c.phone as customer_phone,
    (o.promised_date - current_date)                       as days_left,
    (o.status = 'not_done' and o.promised_date < current_date) as overdue,
    (o.status = 'not_done'
        and o.promised_date >= current_date
        and o.promised_date <= current_date + 2)            as due_soon,
    coalesce(o.total_amount, 0) - o.advance_paid            as balance,
    (select count(*) from received_items r
      where r.order_id = o.id and r.to_return and r.returned_at is null)
                                                            as items_to_return
from orders o
join customers c on c.id = o.customer_id
where o.status <> 'collected';

-- outstanding money, oldest first — age is the point, not the amount
create view outstanding as
select
    o.order_no,
    c.name  as customer_name,
    c.phone as customer_phone,
    coalesce(o.total_amount, 0) - o.advance_paid as amount_due,
    o.status,
    o.payment,
    (current_date - o.promised_date) as days_since_promised
from orders o
join customers c on c.id = o.customer_id
where o.payment <> 'settled'
  and coalesce(o.total_amount, 0) - o.advance_paid > 0
order by o.promised_date asc;

-- ---------------------------------------------------------------
-- order numbers: short and speakable, B-1, B-2, ...
-- A sequence rather than max()+1 so two intakes at once cannot collide.
-- ---------------------------------------------------------------
create sequence order_no_seq start 1;

create or replace function next_order_no() returns text
language sql as $$
    select 'B-' || nextval('order_no_seq')::text;
$$;
