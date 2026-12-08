"""The guard that keeps tests and seeds off the live database. No database needed.

    python -m tests.guard_test
"""
import os
import subprocess
import sys

from scripts.localdb import ROOT, is_local_dsn
from tests.common import Checks

check = Checks()

print("\nlocal databases are allowed")
for dsn in [
    "postgresql://postgres:postgres@localhost:5433/naap_test",
    "postgresql://postgres@127.0.0.1/naap_test",
    "postgresql://postgres@[::1]:5433/naap_test",
    "postgresql://postgres@/stitch?host=/tmp&port=5433",  # Unix socket
]:
    check(f"local: {dsn}", is_local_dsn(dsn))

print("\nanything else is refused")
for dsn in [
    "postgresql://postgres.abc:pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
    "postgresql://postgres:pw@db.abcdefgh.supabase.co:5432/postgres",
    # the old substring check let these through
    "postgresql://u:pw@db.abcdefgh.supabase.co/postgres?application_name=localhost",
    "postgresql://u:pw@localhost.evil.example/postgres",
    "postgresql://u:pw@localhost/naap?host=db.abcdefgh.supabase.co",
]:
    check(f"not local: {dsn.split('@')[1][:45]}", not is_local_dsn(dsn))


def run_suite_with(dsn: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": dsn}
    env.pop("I_KNOW_THIS_IS_NOT_LOCAL", None)
    return subprocess.run([sys.executable, "-m", "tests.smoke_test"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=60)


print("\nthe suites themselves refuse")
r = run_suite_with("postgresql://postgres:pw@db.abcdefgh.supabase.co:5432/postgres")
check("smoke_test refuses Supabase before touching it",
      r.returncode != 0 and "does not look local" in r.stderr, r.stderr[-200:])
r = run_suite_with("postgresql://postgres:postgres@localhost:5433/naap")
check("smoke_test refuses to wipe the local dev database",
      r.returncode != 0 and "not named *_test" in r.stderr, r.stderr[-200:])

check.finish()
