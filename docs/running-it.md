# Where everything runs, and how

Operational reference for Naap. `CLAUDE.md` is what the code must do;
`docs/the-shop.md` is why; this is where it lives and what breaks it.

---

## Production

```
  her phone (Chrome, app added to home screen)
        |
        |  HTTPS
        v
  Render  — Singapore
  one web service, one uvicorn process, FastAPI
  server-rendered HTML, no build step, no CDN
        |
        +-- asyncpg -------> Supabase Postgres   (ap-south-1, Mumbai)
        |                    transaction pooler, port 6543
        |
        +-- httpx ---------> Supabase Storage    (ap-south-1, Mumbai)
                             private bucket `intake`
                             photos reach the browser only as
                             signed URLs, regenerated per page view
```

There is no cache, no queue, no worker process, no CDN and no load balancer.
At 10–30 orders a week there is nothing to scale and nothing worth the
operational surface. Resist adding any of it.

**Why the regions differ.** The database and the photographs are in Mumbai
because that is where the data belongs and where she is. The app is in
Singapore because that is the nearest Render region. The ~40ms between them is
irrelevant for a page showing 40 rows; the alternative was Fly.io in Mumbai,
which trades a dashboard for `flyctl`. Either is fine.

## Local development

```text
  uvicorn app.main:app --env-file .env   -> the same app, on this machine,
                                            against the LIVE Supabase database
```

There is no local database. That was a deliberate choice (8 Dec 2026): no
containers on the dev machine. The cost is that **every click while
developing changes real orders**. Check the values first with
`python scripts/check_env.py`.

The tests never run here. They run on GitHub Actions against a throwaway
Postgres (see Deploying). **They refuse to run against a non-local
`DATABASE_URL`**, and refuse to empty any database not named `*_test`. They
create and modify orders, and the guard exists because one careless `export`
would write junk into a real shop's data.

## Deploying

```
  git push origin main
        |
        v
  GitHub (slvarun/Naap) --> Actions: guard, smoke, perm tests
        |  webhook
        v
  Render: pip install -r requirements.txt
          uvicorn app.main:app --host 0.0.0.0 --port $PORT
          health check GET /healthz
```

Tests run on GitHub Actions on every push, but Render does not wait for them:
a red ✗ in GitHub does not stop the deploy. No staging environment, no Docker
image, no migration step.

**Migrations are NOT applied by the deploy.** They are pasted by hand into the
Supabase SQL editor, in order. This is the single most important operational
fact here: adding `migrations/004_*.sql` and pushing does nothing to
production until a human runs it. Code that assumes a new column exists will
500 on the live site while passing every local test.

Consequences, which are not optional:
- Every migration is **additive and idempotent**. `add column if not exists`,
  `create or replace`, drop-then-create for views that change column order.
- Never edit an applied migration. Add the next number.
- Deploy order is always: run the migration first, then push the code. The old
  code must survive the new schema.

## Environment variables

| Name | What it is | If it is wrong |
| --- | --- | --- |
| `DATABASE_URL` | Supabase **transaction pooler** URI, port 6543 | app fails to boot; asyncpg error in Render logs |
| `SUPABASE_URL` | `https://<ref>.supabase.co` | photos fail; `/healthz` says storage unreachable |
| `SUPABASE_SERVICE_KEY` | the `sb_secret_...` secret key | uploads 401; `/healthz` says storage rejected the key |
| `SUPABASE_BUCKET` | `intake` | `/healthz` says bucket not found |
| `APP_PASSWORD` | the owner's master password and PIN-recovery path | she cannot get in |
| `SESSION_SECRET` | signs the session cookie **and salts every PIN** | see below |
| `SHOP_NAME`, `SHOP_CLOSING_TIME` | wording in the message she sends | cosmetic |

**`SESSION_SECRET` must never change.** It is the PIN salt. Rotating it
invalidates every staff PIN at once, silently — people simply cannot log in and
nothing explains why. If it ever must be rotated, reset every PIN in the same
operation.

**Two traps on `DATABASE_URL`.** Supabase hands it over with a literal
`[YOUR-PASSWORD]` placeholder. And `@` or `#` in the password must be
URL-encoded or the string parses wrong.

**`statement_cache_size=0` is required** in `app/db.py`. Supabase's transaction
pooler does not support prepared statements; without it the app works locally
and fails in production under concurrency.

## Telling whether it is healthy

`GET /healthz` is the only diagnostic, and it is deliberate:

```json
{"ok": true, "db": "ok", "storage": "ok"}
```

`storage` reports the real state — `rejected the key`, `bucket 'intake' not
found`, `unreachable`. It does **not** fail the health check: orders still work
without photographs, and Render should not cycle the service over a storage
problem.

Render's health check watches this path. Without it, Render reports a crashed
process as a successful deploy.

## Known constraints, currently accepted

**Render free tier.** Sleeps after ~15 minutes idle; the next request takes
30–50 seconds. This is fine while only the developer is using it and fatal the
day the owner does — her usage pattern is a few opens a day with long gaps,
so she would hit a cold start nearly every time and conclude it is broken.
**Upgrade to Starter before she uses it.**

**Supabase free tier gives 1GB of storage.** Measurement slips accumulate and
are never deleted, by design. Expect to hit it inside a year. Then either pay,
or move photos to Cloudflare R2 (10GB free, no egress fees) and keep Postgres
where it is.

**No staging environment.** A bad migration hits production directly. The
mitigation is the idempotency rule above, plus testing migrations against a
throwaway Supabase project first when they are not trivial.

**No zero-downtime deploys on free.** A push briefly drops the service.

## What is not automated, and should be known rather than fixed

- **Migrations** — by hand, in the SQL editor.
- **Backups** — Supabase takes daily snapshots. They have **never been
  restored**, which means they are not yet known to work. Restoring one into a
  scratch project, once, before handover is a real task and is still open.
- **Monitoring** — nothing watches `/healthz`. Sentry and UptimeRobot were
  planned and are not set up. Until they are, the failure mode is that she
  quietly stops using a broken app and does not say why.
- **Secrets rotation** — manual, and `SESSION_SECRET` is dangerous to rotate.

## Cost

About ₹600/month once Render moves to Starter. Supabase free covers the rest
for now. Speech-to-text and LLM calls for the planned voice feature add a few
hundred rupees a month at this volume.

That number matters beyond this shop: it is the cost of goods for every
subsequent client, and it is what makes an ₹8,000/month retainer viable.
