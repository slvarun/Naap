-- Staff sign in with a link, not a PIN (008).
--
-- The owner adds someone and sends them a link from her own WhatsApp. The
-- first tap on "Open on this phone" ties the link to that phone, and the
-- link is then used up: a forwarded copy does nothing. Turning a link off,
-- or sending a new one, signs that phone out on its next tap (the session
-- names the link, and auth.resolve_session reads it on every request).
-- The owner herself still signs in with the shop password.
--
-- staff.pin_hash is legacy from here on: unread, kept so the previous
-- deploy keeps working while this one rolls out.

alter table staff add column if not exists phone text;  -- for sending the link only

create table if not exists staff_links (
    id          uuid primary key default gen_random_uuid(),
    staff_id    uuid        not null references staff (id),
    token_hash  text        not null unique,  -- sha256 of the token in the link
    token       text,                         -- kept only until used, so the owner can
                                              -- send it again; cleared on first use
    created_at  timestamptz not null default now(),
    used_at     timestamptz,                  -- when it was opened on a phone
    device      text,                         -- "Android, Chrome": for the owner to recognise
    revoked_at  timestamptz                   -- turned off, or replaced by a newer link
);

create index if not exists staff_links_live_idx on staff_links (staff_id) where revoked_at is null;
