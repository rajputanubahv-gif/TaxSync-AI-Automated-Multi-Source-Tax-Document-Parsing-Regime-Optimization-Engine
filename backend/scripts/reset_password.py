"""Set a new password for an account from the server's own machine (when there is no e-mail set up).

    python scripts/reset_password.py you@mail.com                  asks for the new password twice (hidden)
    python scripts/reset_password.py you@mail.com --turn-off-2fa   also turns 2-step login off (phone and
                                                                   recovery codes lost)
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from taxsync.db.migrate import run_migrations  # noqa: E402
from taxsync.db.session import audit, get_user_by_email, session_scope  # noqa: E402


def reset(email, password, turn_off_2fa=False):
    if len(password) < config.MIN_PASSWORD_LENGTH:
        raise ValueError(f"the password must be at least {config.MIN_PASSWORD_LENGTH} characters")
    with session_scope() as s:
        u = get_user_by_email(s, email.strip().lower())
        if u is None:
            raise LookupError("no account with that email")
        u.password_hash = generate_password_hash(password)
        if turn_off_2fa:
            u.totp_enabled, u.totp_secret, u.totp_last_step, u.recovery_codes = False, None, None, None
        audit(s, "password_reset_on_server", u.id, detail="2-step login turned off" if turn_off_2fa else None)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("email")
    ap.add_argument("--turn-off-2fa", action="store_true")
    a = ap.parse_args()
    run_migrations()
    p1 = getpass.getpass("New password (typing is hidden): ")
    p2 = getpass.getpass("Same password again: ")
    if p1 != p2:
        sys.exit("the two passwords are different - nothing changed")
    try:
        reset(a.email, p1, a.turn_off_2fa)
    except (ValueError, LookupError) as e:
        sys.exit(str(e))
    print("done: new password set for", a.email + (" (2-step login is off)" if a.turn_off_2fa else ""))


if __name__ == "__main__":
    main()
