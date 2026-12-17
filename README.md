# Banarasi Threads — order tracker

A mobile web app for a stitching business. Takes orders, keeps measurement
slips as photographs, tracks what is where, and shows what is about to be
late before it is late.

## What it deliberately does not do

- No per-operation stages. Three statuses: not done, done, collected.
- No typed measurements. The photograph of her handwritten slip *is* the record.
- No WhatsApp API. Messages are composed here and sent by her, one tap, from
  her own WhatsApp.
- Nothing is auto-sent to a customer about a delay or about money. The app
  tells her; she decides.
- Nothing measures tailor productivity.

## Running it on this machine

There is no local database. The app on your machine uses **the live Supabase
database and bucket**, the same ones Render uses. Every click changes her real
orders, so treat it like using the live site.

Needs Python 3.10 or newer. Commands are for PowerShell on Windows; on
macOS/Linux use `.venv/bin/python` and `cp`.

```powershell
git clone https://github.com/slvarun/Naap.git
cd Naap
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env                                   # then fill in the live values
.venv\Scripts\python scripts\check_env.py                 # every line PASS before going on
.venv\Scripts\python -m uvicorn app.main:app --reload --env-file .env
```

Open <http://localhost:8000> (use `localhost`: the session cookie is `Secure`,
and browsers only relax that for localhost). The owner signs in with
`APP_PASSWORD`; everyone else with the link made for them on People.

`--env-file .env` loads the values for the app only, so they never sit in your
shell where a test run could pick them up.

### Trying it on a phone

The phone must be on the same Wi-Fi as the laptop. In PowerShell:

```powershell
$env:LAN_TESTING = "1"
.venv\Scripts\python -m uvicorn app.main:app --reload --env-file .env --host 0.0.0.0
```

Then on the phone open `http://<laptop's Wi-Fi IPv4 from ipconfig>:8000`.
`LAN_TESTING=1` lets the sign-in cookie travel over plain http, and only for
home-network addresses. It is for this laptop only: never set it on Render.
The phone is using the live database, just like the laptop.

### Demo data

```powershell
.venv\Scripts\python scripts\demo.py add       # into the database .env points at, i.e. LIVE
.venv\Scripts\python scripts\demo.py remove    # deletes exactly the demo rows
.venv\Scripts\python scripts\demo.py status
```

Nine customers and orders (overdue, due soon, ready, collected but unpaid,
settled) and three staff: `DEMO-Suresh` (cutting master), `DEMO-Padma` and
`DEMO-Razia` (workers), each with a sign-in link that `add` prints. Every name
starts with `DEMO-`, and that prefix is all `remove` matches on. **Run
`remove` before she starts using it for real**: it turns their links off. If no orders are left afterwards, numbering
restarts at B-1.

`scripts/migrate.py` and `scripts/seed.py` only work against a Postgres on
this machine and refuse Supabase. Migrations reach the live database by hand,
in the Supabase SQL editor.

### Layout

```text
app/main.py        builds the app, mounts routers     app/auth.py     sessions, require()
app/config.py      environment                        app/db.py       Postgres pool
app/helpers.py     phone, money, dates                app/storage.py  private photo bucket
app/web.py         templates, static, the IST clock   app/routes/     one module (or package) per area
app/templates/     pages, and a folder per big page   app/static/     css/ by area, one script per job
migrations/        append-only SQL, NNN_name.sql      scripts/        check_env (+ env_checks/); migrate, seed
tests/             smoke (+ smoke/), perm, login, guard  .github/  runs the tests on every push
```

## Production setup

1. **Supabase**: create a project in `ap-south-1` (Mumbai).
   - SQL editor → run each file in `migrations/` in order, by hand. The
     scripts in `scripts/` refuse to touch a non-local database.
   - Storage → new bucket named `intake`, **private**
   - Project Settings → Database → copy the pooled connection URI (port 6543)
   - Project Settings → API → copy the `service_role` key

2. **Check the values before they go into Render.** Render's dashboard is
   filled in by hand and `render.yaml` is not used, so nothing else checks them.
   Your `.env` holds the same live values the local app uses (git ignores it,
   and every other `.env.*` file except `.env.example`):

   ```powershell
   .venv\Scripts\python scripts\check_env.py       # or --env-file <other file>
   ```

   It checks each piece separately and prints one line per check, saying
   what is wrong and where in Supabase to fix it:

   | Check | Fails when |
   | --- | --- |
   | `database` | URL doesn't parse; `[YOUR-PASSWORD]` left in; `@` `#` `/` unencoded in the password; wrong pooler user; can't connect or log in. Warns on port 5432 instead of the 6543 transaction pooler |
   | `schema` | a migration is missing, by file name (tables, `staff`, `orders.off_site`, the views) |
   | `url` | `SUPABASE_URL` unreachable, has a path, or is a different project from `DATABASE_URL` |
   | `key` | publishable or anon key instead of a secret one, a key from another project, or storage rejects it (`apikey` header for `sb_secret_`, plus `Bearer` for legacy JWTs) |
   | `bucket` | `SUPABASE_BUCKET` doesn't exist, **or is public**: customers' slips would be readable by anyone with a link |
   | `secrets` | `APP_PASSWORD` / `SESSION_SECRET` missing or still the `.env.example` defaults |

   It only reads. It never writes to the database or the bucket, and never
   prints a secret. It exits 1 on any FAIL; WARN lines don't fail it. Only
   the file is read, not your shell variables, so what passes is exactly what
   you paste. With no `--env-file` it checks `.env`.

3. **Render**: New Web Service → connect this repo.
   Paste the same values: `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`,
   `SUPABASE_BUCKET`, `APP_PASSWORD`, `SESSION_SECRET`. Health check path `/healthz`.
   `SESSION_SECRET` must stay the value Render already has: changing it signs everyone out.

4. **Domain** — CNAME `app` → the Render URL. Render issues the certificate.

5. On her phone: open the site, then "Add to Home Screen".

## Before handing it over

- [ ] Restore the Supabase backup into a scratch project and confirm the data
      and photos come back. A backup you have never restored is not a backup.
- [ ] Ask her the baseline: how many orders went out late last month?
      There is no second chance to capture that number.

## Tests

The tests run **on GitHub, on every push** (`.github/workflows/tests.yml`),
against a throwaway Postgres that exists only for that run. Results are in the
repo's **Actions** tab, and a red ✗ appears next to any commit that broke
something. Nothing runs on your machine, and nothing touches Supabase.

| Suite | Checks |
| --- | --- |
| `tests.guard_test` | 11: the suites refuse any non-local database |
| `tests.smoke_test` | 148 functional: auth, intake, phone normalisation, the due-soon boundary, reversal for alterations, payment independent of status, two people on one phone number, customer suggestions, every photo reaching the board, editing and deleting an order, one order per Save however often it is tapped, each order showing only its own photos, notes and photos added to an order (or filed as a measurement slip), several photos per field, a form from before that change still saving its photos, the board's three places and its find box (by order number too), the slip photo needed only when measured from the customer, a garment brought back for alteration making one new linked order and leaving the old one untouched |
| `tests.perm_test` | 127 permission, by URL, per role, the sign-in cookie, who may edit or delete, the cutting master's order page showing everything but money, and his three places and find box never showing a surname, phone or money, a tailor chosen only once an order is cut, Stitching for the owner and cutting master only, the tailors' queue: no customer or money, only cut orders nobody has, one at a time, only by a tailor, and sign-in links made, turned off or removed by the owner only |
| `tests.login_test` | 67 sign-in: the shop password for the owner and no names on the page; a link made on adding someone and offered in WhatsApp; opening it using nothing up (WhatsApp's preview), Open using it once, on one phone; a used, replaced, turned-off, week-old or owner's link refused; forged cookies refused; a session ending when the link is turned off or replaced, the person removed or made owner, or the shop password changed; the 5-try lockout, even for guesses sent all at once |

Two guards keep them off anything that matters. They refuse any
`DATABASE_URL` whose host is not the machine they run on, and they refuse to
empty a database whose name does not end in `_test`.

To run them yourself, you'd need a Postgres on this machine (port 5432, user
and password `postgres`), then `python -m tests.smoke_test` etc.

Green tests are not proof that a screen looks right. Render anything you
change and look at it.
