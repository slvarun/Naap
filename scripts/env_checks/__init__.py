"""The checks behind scripts/check_env.py, one module per thing checked.

    report.py    printing PASS / WARN / FAIL, with every secret blanked out
    database.py  checks 1 and 2: DATABASE_URL, and the migrations applied
    storage.py   checks 3 to 5: the Supabase key and the photo bucket
    secrets.py   check 6: APP_PASSWORD and SESSION_SECRET
"""
