-- 006: several photos where there was one.
-- Idempotent: safe to run twice, and worth running again just after the new
-- code is deployed (see the copy steps below).
--
-- A measurement slip needs nothing here: several photos of a slip are
-- several slips, each its own row, already.
--
-- Something they left with us (a dupatta) and a note can now carry several
-- photos: the front and the border of a fabric are one thing, not two
-- things to give back.

-- ---------------------------------------------------------------
-- photos of something they left with us
-- ---------------------------------------------------------------
create table if not exists received_item_photos (
    id          uuid primary key default gen_random_uuid(),
    item_id     uuid        not null references received_items (id) on delete cascade,
    photo_key   text        not null,
    created_at  timestamptz not null default clock_timestamp()  -- not now(): photos saved together keep their order
);
create index if not exists received_item_photos_item_idx on received_item_photos (item_id, created_at);

-- Every photo already taken is copied across. received_items.photo_key is
-- left in place, unused by the new code, so the code deployed before this
-- one keeps working until the new deploy; anything it saves in between is
-- picked up by running this file again. A later migration can drop it.
insert into received_item_photos (item_id, photo_key, created_at)
select r.id, r.photo_key, r.created_at
from received_items r
where r.photo_key is not null
  and not exists (select 1 from received_item_photos p
                  where p.item_id = r.id and p.photo_key = r.photo_key);

-- ---------------------------------------------------------------
-- photos on a note
-- ---------------------------------------------------------------
create table if not exists order_note_photos (
    id          uuid primary key default gen_random_uuid(),
    note_id     uuid        not null references order_notes (id) on delete cascade,
    photo_key   text        not null,
    created_at  timestamptz not null default clock_timestamp()  -- not now(): photos saved together keep their order
);
create index if not exists order_note_photos_note_idx on order_note_photos (note_id, created_at);

insert into order_note_photos (note_id, photo_key, created_at)
select n.id, n.photo_key, n.created_at
from order_notes n
where n.photo_key is not null
  and not exists (select 1 from order_note_photos p
                  where p.note_id = n.id and p.photo_key = n.photo_key);

-- A note with photos and no words has nothing in order_notes itself now:
-- the app checks that a note says or shows something before saving it.
alter table order_notes drop constraint if exists order_notes_says_something;
