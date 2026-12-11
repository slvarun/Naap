"""Check 6: the app's own secrets are set, and not the examples."""
from .report import EXAMPLE_DEFAULTS, Report

def check_app_secrets(r: Report, env: dict) -> None:
    for name, where, min_len in [
        ("APP_PASSWORD", "It is the owner's master password.", 8),
        ("SESSION_SECRET", "It signs sessions and salts every PIN.", 32),
    ]:
        v = env.get(name, "")
        if v in EXAMPLE_DEFAULTS:
            what = "not set" if not v else "still the .env.example default"
            r.fail("secrets", f"{name} is {what}. {where} Choose a real value.")
        elif len(v) < min_len:
            r.warn("secrets", f"{name} is only {len(v)} characters; use at least {min_len}.")
        else:
            r.ok("secrets", f"{name} set ({len(v)} characters), not a default")
    r.line("NOTE", "secrets", "SESSION_SECRET must match what Render has now: changing it "
                              "invalidates every staff PIN (docs/running-it.md).")
