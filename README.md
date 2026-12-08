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

## Local development

Needs Docker Desktop (running) and Python 3.10 or newer. Commands are for
PowerShell on Windows; on macOS/Linux use `.venv/bin/python` and `cp`.

```powershell
git clone https://github.com/alvarun/Naap.git
cd Naap
docker compose up -d --wait                    # Postgres 16 on localhost:5433
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env                         # already points at the docker database

.venv\Scripts\python -m scripts.migrate        # creates db "naap", applies migrations/ in order
.venv\Scripts\python -m scripts.seed           # sample shop; --reset to start over
.venv\Scripts\python -m uvicorn app.main:app --reload --env-file .env
```

Open <http://localhost:8000> (use `localhost`: the session cookie is `Secure`,
and browsers only relax that for localhost). Seed logins:

| Name | PIN | Role |
| --- | --- | --- |
| Amma | 1111 | owner (or leave name blank and use `APP_PASSWORD`) |
| Suresh | 2222 | cutting master |
| Padma | 3333 | worker |
| Razia | 4444 | worker |

The seed has two overdue orders, two due soon, one ready, one collected but
unpaid, one collected and settled, and one off-site with Suresh. It has no
measurement slips, because those are photos in the Supabase bucket. Photo
upload only works if `.env` has real `SUPABASE_*` values.

`docker compose down -v` throws the database away entirely.

### Layout

```text
app/main.py        builds the app, mounts routers     app/auth.py     PINs, sessions, require()
app/config.py      environment                        app/db.py       Postgres pool
app/helpers.py     phone, money, dates                app/storage.py  private photo bucket
app/web.py         templates, static, the IST clock   app/routes/     one module per area
migrations/        append-only SQL, NNN_name.sql      scripts/        migrate, seed (local only)
tests/             smoke, permission, guard
```

## Production setup

1. **Supabase**: create a project in `ap-south-1` (Mumbai).
   - SQL editor → run each file in `migrations/` in order, by hand. The
     scripts in `scripts/` refuse to touch a non-local database.
   - Storage → new bucket named `intake`, **private**
   - Project Settings → Database → copy the pooled connection URI (port 6543)
   - Project Settings → API → copy the `service_role` key

2. **Render** — New Web Service → connect this repo → **Starter plan**.
   Set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `APP_PASSWORD`.
   Health check path `/healthz`.

3. **Domain** — CNAME `app` → the Render URL. Render issues the certificate.

4. On her phone: open the site, then "Add to Home Screen".

## Before handing it over

- [ ] Restore the Supabase backup into a scratch project and confirm the data
      and photos come back. A backup you have never restored is not a backup.
- [ ] Ask her the baseline: how many orders went out late last month?
      There is no second chance to capture that number.

## Tests

With the docker database up (no other setup needed, the suites migrate their own):

```powershell
.venv\Scripts\python -m tests.smoke_test    # 30 functional
.venv\Scripts\python -m tests.perm_test     # 37 permission, by URL, per role
.venv\Scripts\python -m tests.guard_test    # 11: the never-touch-Supabase guard
```

They run against a real Postgres with no mocks for the database, in a separate
database, `naap_test`. Each run empties it and starts from known data, so
your seeded dev data in `naap` is never touched.

Two guards stop them writing anywhere that matters. They refuse any
`DATABASE_URL` whose host is not this machine, and they refuse to empty a
database whose name does not end in `_test`. Leave `DATABASE_URL` unset in
your shell. The `--env-file .env` above keeps it out of the shell.

Smoke covers auth, intake, phone normalisation, the due-soon boundary, status
reversal for alterations, payment moving independently of status, and two
people sharing one phone number. Green tests are not proof that a screen
looks right. Render anything you change and look at it.
