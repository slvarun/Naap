"""Check an env file's live credentials before they go into Render.

    python scripts/check_env.py                         # reads .env
    python scripts/check_env.py --env-file .env.render  # the values meant for Render

Render's dashboard is configured by hand and render.yaml is not used, so
nothing else verifies these. Each check runs on its own and prints one line:
PASS, WARN (works, but fix it) or FAIL (will break), with where to fix it.
Exits 1 if anything FAILs.

Only the file is read; variables already set in your shell are ignored, so
what is checked is exactly what you will paste.

Read-only: it connects and looks, and never writes to the database or the
bucket. It never prints a secret. Every line is also passed through a
redactor that blanks out each secret value, in case a library echoes one.
"""
import asyncio
import pathlib
import sys
from urllib.parse import unquote, urlsplit

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so `python scripts/check_env.py` works
    sys.path.insert(0, str(ROOT))

from scripts.env_checks.database import check_database  # noqa: E402
from scripts.env_checks.report import Report  # noqa: E402
from scripts.env_checks.secrets import check_app_secrets  # noqa: E402
from scripts.env_checks.storage import check_storage  # noqa: E402
from scripts.localdb import read_env_file  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    path = ROOT / ".env"
    if "--env-file" in args:
        i = args.index("--env-file")
        if i + 1 >= len(args):
            print("usage: python scripts/check_env.py [--env-file PATH]")
            return 2
        path = pathlib.Path(args[i + 1])
    if not path.exists():
        print(f"No such file: {path}. Copy .env.example and fill it in.")
        return 2

    env = read_env_file(path)
    db = env.get("DATABASE_URL", "")
    try:
        p = urlsplit(db)
        db_password = p.password or ""
    except ValueError:
        db_password = ""
    # the password as written and decoded, plus anything after the last ':' in
    # the authority, in case the URL is malformed enough that urlsplit misreads it
    authority = db.split("://", 1)[-1].rsplit("@", 1)[0]
    raw_pw = authority.split(":", 1)[1] if ":" in authority else ""
    r = Report([db, db_password, unquote(db_password), raw_pw, unquote(raw_pw),
                env.get("SUPABASE_SERVICE_KEY", ""), env.get("APP_PASSWORD", ""),
                env.get("SESSION_SECRET", "")])

    print(f"Checking {path.name}  (values from the file only; shell variables ignored)\n")
    db_ref = asyncio.run(check_database(r, db))
    check_storage(r, env, db_ref)
    check_app_secrets(r, env)

    print("\nAll checks passed." if not r.failed else
          "\nSomething above will break in production. Fix each FAIL, then run this again.")
    return 1 if r.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
