# Naap — order tracker for a stitching business

Built for Banarasi Threads, Hyderabad. ~10-30 orders/week, in-house tailors,
a cutting master who also works from his own place, roughly half the fabric
brought in by customers.

## Run it

No local database and no containers, by the owner's choice. The local app
runs against the LIVE Supabase database: every click is real data.

```powershell
.venv\Scripts\python scripts\check_env.py      # verify .env before anything else
.venv\Scripts\python -m uvicorn app.main:app --reload --env-file .env
```

Tests run on GitHub Actions (`.github/workflows/tests.yml`) against a
throwaway Postgres. They REFUSE any non-local host and refuse to empty any
database not named `*_test`. Never point them at Supabase. Suites:
`tests.smoke_test` (148), `tests.perm_test` (127), `tests.login_test` (67),
`tests.guard_test` (11).

Code layout: `app/routes/` has one module per area; a new route goes in the
module for its area and is registered in `app/routes/__init__.py`. An area
that grows past ~200 lines becomes a package whose `__init__` combines the
parts' routers and says what each file holds: `routes/orders/` (one order:
detail, actions, notes, edit, delete), `routes/board/` and `routes/cutting/`. Templates do the
same (`board/` one file per place, `edit/` one per fieldset). CSS is
`static/css/*.css`, linked from `base.html` in a fixed order (it was one
file; the order is the cascade). The look is a Banarasi saree: colours
are tokens in `base.css` (jamun frame, zari gold, silk purple), and
`zari.css` loads last with the woven border, surfaces and sign-in. Scripts share `window.Naap`: a helper file
loads before its user (`photo-shrink.js` → `photo.js`, `draft-store.js` →
`draft-banner.js`, `draft.js`). The smoke test runs the sections in
`tests/smoke/` in order; each has `run(c, check, s)`.
A half-filled new order is kept on the phone only (`app/static/draft*.js`:
text in localStorage, photos in IndexedDB) and is dropped only when the save
redirect carries `?saved=1`, so a failed save never loses it.
A measurement slip is the customer's but `order_id` names the order it was
taken with (004): an order shows only its own photos, never another order's
of the same person; only the cutting screen falls back to the latest on file,
labelled as such. Every new-order form carries an `intake_token`: one order
per token, under an advisory lock, so repeated taps on Save make one order. A fixed path like
`/customers/suggest` must be declared before `/customers/{cid}`.
Every photo field takes up to 10 photos (`_photo.html` + `photo.js`: one
`<input multiple>` that keeps each pick). Photos are shrunk on the phone to
~2000 px, never measurement slips: several slip photos are several slip rows.
A thing left with us, or a note, keeps its photos in `received_item_photos` /
`order_note_photos` (006); `received_items.photo_key` and
`order_notes.photo_key` are legacy, unread, kept so the previous deploy works.
The owner's board is three places (`routes/board/`): In work (with the tape,
grouped by day), Ready, Collected (last 30 days), plus a find box over every
order. It reads `orders` directly: `live_orders` was made with `o.*` in 001,
and Postgres froze its columns then, so it has no `assigned_to`.
The cutting master's screen is his two places (`routes/cutting/screen.py`):
To cut (the tape, with slips) and To assign, plus a find box that matches
only what `cutting_order` shows him (never a surname or phone). It reuses
the board's strip of places (`board/_places.html`, `home="/cutting"`).
Sections are a sidebar (`base.html`, `side.css`; on a phone a menu button
slides it in, `nav.js`), by role: the owner's six, the cutting master's
Cutting and Stitching, a tailor's My work. Find opens from a magnifier.
Stitching (`routes/stitching.py`, owner and cutting master) lists every
tailor with what they're on, and the cut orders waiting for one.
A cut order with nobody on it is in the tailors' queue on `/mine`: a tailor
takes one (`/orders/{id}/claim`, workers only) or puts their own back
(`/release`). One unfinished order at a time, for taking only: the cutting
master may still give a busy tailor more. Taking is not logged or counted.
An alteration is a new order linked to the old (`orders.alteration_of`,
007, `routes/orders/alteration.py`); the old order is never reopened. She
chooses each time whether it needs cutting: if not, it is marked cut at once
and goes straight to the queue. The garment brought back is a received item.
A tailor is chosen only once an order is cut: `/orders/{id}/assign` refuses
otherwise (taking a tailor off is always allowed). Picking from the list
saves it (`data-save-on-pick` in forms.js); there is no Assign button.
Find: an order number ("B-24", "b24", "#24", "24") finds that order alone,
any status; four or more bare digits also search phones (owner only), with
the order first (`helpers.order_no_in`).
No work leaves the shop: the cut pieces come back next morning, so there is
no "taking it with me", no Away place. `orders.off_site`/`off_site_since`
(003) are legacy, unread, kept so the previous deploy works.
A new order needs a photo of the slip when measured from the customer; not
when measured from a garment they brought or already on file
(`intake.SLIP_NOT_NEEDED`, `slip-rule.js`). Dates on the board use `shop_today()`
(IST), not `current_date` (UTC on Supabase) or `date.today()` (UTC on Render).
Tests count days with `shop_today()` too: CI runs on UTC, and between midnight
and 5:30 IST `date.today()` there is a day behind the app.
Timestamps shown to a person go through the `clock` template filter (IST):
asyncpg returns `timestamptz` in UTC, and `strftime('%-I')` crashes on Windows.

## Decisions — do not reopen these without being asked

These were argued through properly. Changing one means changing the product,
not just the code.

- **Three order statuses only**: `not_done`, `done`, `collected`, set by hand.
  Overdue and due-soon are **computed in views**, never stored, never typed.
  "Cut" is a timestamp (`cut_at`), deliberately not a fourth status.
- **Payment is independent of status.** Collected does not mean paid; regulars
  take the garment and settle later. Both dimensions move separately.
- **Measurements are photographs** of her handwritten slips. Never extracted
  into fields, never OCR'd into a record a tailor cuts from. A misread
  measurement destroys a garment, possibly made from the customer's own cloth.
  `measurement_source` records whether it came from the person, the file, or a
  sample garment they brought — a sample carries that garment's fit built in.
- **Voice notes handle status only.** Never measurements, never money. Digits
  are what speech recognition mangles worst.
- **No WhatsApp Business API.** Messages are composed by the app and sent by
  the owner, one tap, from her own WhatsApp.
- **Nothing is ever auto-sent to a customer** about a delay or about money.
  The app tells her; she decides. This is not configurable — it is not built.
- **Nothing measures tailor productivity.** The status log makes it possible;
  do not. The moment tailors suspect monitoring, the updates stop being honest.
- **Postgres, not Mongo.** Chosen because Supabase bundles database, storage and
  backups in one service; JSONB covers the variable-shaped fields.
- **Not self-hosted.** Render + Supabase (ap-south-1). The old laptop is for
  local development and holding backup copies only.

## Permission model

Three roles, and the boundary lives in Postgres views rather than in templates —
a template bug cannot leak what the view does not select.

| | owner | cutting master | worker |
|---|---|---|---|
| Money, outstanding, customer list | yes | no | no |
| Measurement slips | yes | yes | no |
| Customer name | full | first name only | none |
| Status changes | any | any | own orders only, never `collected` |
| One order in full (`/cutting/orders/{id}`, no money) | yes | yes | no |
| Notes and photos on an order | add, read | add, read | no |

`worker_queue` has no customer or money columns at all. Keep it that way.
The cutting master's order page reads `cutting_order` (005): no money, no
phone, first name only; its History leaves out the owner's edit entries,
which name money and phone numbers. Notes (`order_notes`) are added, never
edited, and are signed with a name, never counted per person.
When adding a screen, scope the route with `require(request, *ROLES)` — there
is no implicit access, and `perm_test.py` checks by URL, not by menu.

Sign-in (008): no PINs. The owner signs in with APP_PASSWORD; the sign-in
page lists no names. Everyone else signs in with a link (`links.py`,
`routes/join.py`): adding someone on People makes it, and she sends it from
her own WhatsApp (`wa.me`, never sent by the app). Opening the link only shows
a page: WhatsApp fetches every link for its preview, so only the POST from
"Open on this phone" uses it, once, on that phone. Unused, it lapses after
7 days. One live link per person: a new one turns the old one off. The owner
never signs in by link (`LINK_ROLES`); making someone owner turns their link
off. The database keeps the token's sha256, and the token itself only until
used (so an unused link can be sent again). An iPhone keeps a home-screen
app's cookies apart from Safari's, so on an iPhone the link page says to add
the icon first (its per-link manifest starts at the link) and use it from
there. The cookie carries only a staff id, the link id and a keyed
fingerprint (or, for the owner, a fingerprint of APP_PASSWORD);
`resolve_session` reads staff and link on every request, so role comes from
the database, and turning a link off, removing someone or changing the shop
password ends the session on the next tap. Never put a role in the cookie.
5 wrong shop passwords lock it for 15 minutes (in memory: one process);
sign-ins take turns (`_one_at_a_time`), so guesses sent all at once are
still stopped at 5. `staff.pin_hash` is legacy, unread.
Installing (`routes/app_shell.py`, `static/install.js`, `static/sw.js`): a
manifest with plain and maskable icons (`static/icons/`, drawn in
`icon.svg`), and a service worker at `/sw.js` that only shows `/offline`
when a page can't load. It caches no order, photo or form, so nobody sees
an old order as current. Chrome offers to install only over https (not on
the home Wi-Fi); the sidebar's "Add to home screen" and `/welcome` appear
from that offer. `/welcome` never moves on by itself.

## Things that have already bitten

- **Never name a column something `dict` has.** `items` collided with
  `Record.items()`; Jinja resolved the method and rendered
  `<built-in method items>`. All 29 tests passed while the main screen was
  garbage. It is `garments` now.
- **asyncpg binds by Python type.** A date column needs a `date`, not a string,
  even with an explicit `::date` cast. Money needs `Decimal`, not `float`.
- **Supabase secret keys (`sb_secret_...`) are not JWTs** and must go in the
  `apikey` header, not `Authorization: Bearer`. `app/storage.py` detects both.
- **`create or replace view` cannot insert a column mid-list.** Drop and
  recreate.
- **Secure cookies need an HTTPS origin in tests** — `TestClient(app,
  base_url="https://testserver")`, or every authed assertion silently tests
  the login page.

## Still to build

Voice note status updates (Telugu/English code-switched, transcribe then match
against the live order list — constrain the output space, never free-extract,
always confirm back). The morning summary message to the owner. Customer status
lookups.

Benchmark speech providers on her actual voice before picking one, and measure
correct order-match rate, not word error rate.
