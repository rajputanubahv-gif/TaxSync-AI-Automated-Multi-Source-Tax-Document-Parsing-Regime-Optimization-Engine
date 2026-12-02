"""A throw-away TaxSync AI server for the browser tests (frontend/e2e, Playwright).

    python scripts/e2e_server.py            (port 5077; the Playwright config starts it by itself)

Never touches your real data: its own temporary SQLite database and upload folder, its own keys, no e-mail,
and a fake pipeline instead of the models (every upload is read as the same Form 16 in a fraction of a second).
It also creates an admin account for the admin tests: admin@e2e.test / e2e-admin-pass
"""
import base64
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="taxsync_e2e_"))
PORT = int(os.getenv("E2E_PORT", "5077"))
# set BEFORE config is imported - environment variables win over backend/.env
os.environ.update({
    "TAXSYNC_ENV": "development", "SECRET_KEY": secrets.token_urlsafe(32),
    "ENCRYPTION_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    "DATABASE_URL": f"sqlite:///{(TMP / 'e2e.db').as_posix()}", "UPLOAD_DIR": str(TMP / "uploads"),
    "LOAD_MODELS": "0", "FRONTEND_DIST": str(ROOT.parent / "frontend" / "dist"),
    "SMTP_HOST": "", "BREVO_API_KEY": "", "APP_URL": "", "REQUIRE_EMAIL_VERIFICATION": os.getenv("E2E_REQUIRE_VERIFY", "0"),
    "RATE_LIMIT_LOGIN": "200 per minute", "RATE_LIMIT_UPLOAD": "200 per hour", "HOST": "127.0.0.1",
    "LOG_LEVEL": "WARNING",
})
sys.path.insert(0, str(ROOT))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from taxsync.db.models import User  # noqa: E402
from taxsync.db.session import session_scope  # noqa: E402

ADMIN = ("admin@e2e.test", "e2e-admin-pass")


class FakePipeline:
    """reads every file as the same salaried Form 16 (salary 15,00,000, TDS 90,000)"""
    classifier = object()

    def process_document(self, data, filename, doc_type=None, progress=None):
        for i in range(4):
            if progress:
                progress(f"step {i + 1} of 4", i / 4)
            time.sleep(0.15)
        field = lambda v: {"value": v, "raw": v, "conf": 0.97, "valid": True}   # noqa: E731
        return {"doc_type": doc_type or "form16", "file": filename, "pages": 1, "issues": [],
                "doc_type_detail": {"doc_type": doc_type or "form16", "confidence": 0.95, "uncertain": False},
                "fields": {"TAN": field("ABCD12345E"), "CERT_NO": field("C1"), "EMPLOYER_NAME": field("ACME PRIVATE LIMITED"),
                           "EMPLOYEE_PAN": field("ABCPE1234F"), "EMPLOYEE_NAME": field("TEST PERSON")},
                "form16": {"amount_paid": "1500000.00", "tds_deducted": "90000.00", "tds_deposited": "90000.00"},
                "review": {"needed": False, "flags": []}}


def main():
    if not (ROOT.parent / "frontend" / "dist" / "index.html").exists():
        sys.exit("build the web app first: cd frontend; npm run build")
    app = create_app(FakePipeline(), sync_jobs=False, background=False)
    with session_scope() as s:
        s.add(User(email=ADMIN[0], password_hash=generate_password_hash(ADMIN[1]), is_admin=True, email_verified=True))
    print(f"e2e server on http://127.0.0.1:{PORT}  (data in {TMP})", flush=True)
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
