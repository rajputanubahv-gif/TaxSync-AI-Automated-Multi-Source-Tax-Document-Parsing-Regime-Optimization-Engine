"""Give an existing account admin rights (can read /api/admin/audit).   python scripts/make_admin.py you@mail.com"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from taxsync.db.migrate import run_migrations          # noqa: E402
from taxsync.db.session import get_user_by_email, session_scope  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/make_admin.py <email>")
    run_migrations()
    with session_scope() as s:
        u = get_user_by_email(s, sys.argv[1])
        if not u:
            sys.exit("no account with that email - register in the app first")
        u.is_admin = True
    print("done:", sys.argv[1], "is now an admin")
