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

## Setup

1. **Supabase** — create a project in `ap-south-1` (Mumbai).
   - SQL editor → run `migrations/001_init.sql`
   - Storage → new bucket named `intake`, **private**
   - Project Settings → Database → copy the pooled connection URI (port 6543)
   - Project Settings → API → copy the `service_role` key

2. **Local run**

   ```bash
   cp .env.example .env     # fill it in
   pip install -r requirements.txt
   set -a && source .env && set +a
   uvicorn app.main:app --reload
   ```

3. **Render** — New Web Service → connect this repo → **Starter plan**.
   Set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `APP_PASSWORD`.
   Health check path `/healthz`.

4. **Domain** — CNAME `app` → the Render URL. Render issues the certificate.

5. On her phone: open the site, then "Add to Home Screen".

## Before handing it over

- [ ] Restore the Supabase backup into a scratch project and confirm the data
      and photos come back. A backup you have never restored is not a backup.
- [ ] Ask her the baseline: how many orders went out late last month?
      There is no second chance to capture that number.

## Tests

```bash
PYTHONPATH=. python3 smoke_test.py
```

Runs against a real Postgres, no mocks for the database. Covers auth, intake,
phone normalisation, the due-soon boundary, status reversal for alterations,
payment moving independently of status, and two people sharing one phone number.
