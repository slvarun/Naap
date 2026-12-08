# Naap — order tracker for a stitching business

Built for Banarasi Threads, Hyderabad. ~10-30 orders/week, in-house tailors,
a cutting master who also works from his own place, roughly half the fabric
brought in by customers.

## Run it

Full steps are in README.md ("Local development"). In short (Windows):

```powershell
docker compose up -d --wait                       # Postgres 16, localhost:5433
.venv\Scripts\python -m scripts.migrate           # dev db "naap"
.venv\Scripts\python -m scripts.seed --reset      # sample shop, PINs 1111-4444
.venv\Scripts\python -m uvicorn app.main:app --reload --env-file .env
```

Tests need a real Postgres and will REFUSE to run against anything that is not
localhost, or to empty any database not named `*_test`. They reset `naap_test`
from scratch every run. Never point them at Supabase.

```powershell
.venv\Scripts\python -m tests.smoke_test    # 30 functional
.venv\Scripts\python -m tests.perm_test     # 37 permission
.venv\Scripts\python -m tests.guard_test    # 11 local-db guard
```

Code layout: `app/routes/` has one module per area; a new route goes in the
module for its area and is registered in `app/routes/__init__.py`.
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
| Off-site toggle | yes | yes | no |

`worker_queue` has no customer or money columns at all. Keep it that way.
When adding a screen, scope the route with `require(request, *ROLES)` — there
is no implicit access, and `perm_test.py` checks by URL, not by menu.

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
