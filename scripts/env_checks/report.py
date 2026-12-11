"""Printing each check's result, with every secret blanked out, and what
the checks share."""
import pathlib
from urllib.parse import urlsplit

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent

# Values copied from .env.example, plus the code's fallback in app/config.py
EXAMPLE_DEFAULTS = {"change-me", "generate-a-long-random-string", "dev-secret", ""}

SB_DB = "Supabase → Project Settings → Database → Connection string → Transaction pooler"
SB_KEYS = "Supabase → Project Settings → API Keys → Secret keys"
SB_STORAGE = "Supabase → Storage"


class Report:
    def __init__(self, secrets: list[str]):
        # longest first, so a secret containing another is blanked whole.
        # Supabase's placeholder is not a secret, and the message must name it.
        not_secret = {"[YOUR-PASSWORD]", "YOUR-PASSWORD"}
        self.secrets = sorted({s for s in secrets if s and len(s) >= 4 and s not in not_secret},
                              key=len, reverse=True)
        self.failed = False

    def redact(self, text: str) -> str:
        for s in self.secrets:
            text = text.replace(s, "***")
        return text

    def line(self, level: str, check: str, msg: str) -> None:
        if level == "FAIL":
            self.failed = True
        print(self.redact(f"{level:4}  {check:9} {msg}"))

    def ok(self, check, msg): self.line("PASS", check, msg)
    def warn(self, check, msg): self.line("WARN", check, msg)
    def fail(self, check, msg): self.line("FAIL", check, msg)


def err(e: BaseException) -> str:
    """An exception as text. Still goes through the redactor when printed."""
    s = str(e).strip().splitlines()[0] if str(e).strip() else ""
    return f"{type(e).__name__}: {s}" if s else type(e).__name__


def project_ref_from_db(host: str, user: str) -> str | None:
    if host.startswith("db.") and host.endswith(".supabase.co"):   # direct
        return host.split(".")[1]
    if user.startswith("postgres."):                                # pooler
        return user.split(".", 1)[1]
    return None


def project_ref_from_url(url: str) -> str | None:
    host = urlsplit(url).hostname or ""
    return host.split(".")[0] if host.endswith(".supabase.co") else None
