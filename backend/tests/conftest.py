"""Test settings - set BEFORE any app module is imported: throw-away database, keys and upload folder,
no real models (a fake pipeline is injected)."""
import base64
import os
import secrets
import sys
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="taxsync_test_"))
os.environ.update({
    "TAXSYNC_ENV": "development",
    "SECRET_KEY": secrets.token_urlsafe(32),
    "ENCRYPTION_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    # TEST_DATABASE_URL=postgresql+psycopg2://... runs the same tests on an EMPTY PostgreSQL database
    "DATABASE_URL": os.getenv("TEST_DATABASE_URL") or f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    "UPLOAD_DIR": str(_tmp / "uploads"),
    "LOAD_MODELS": "0",
    "FRONTEND_DIST": str(_tmp / "no_frontend"),
    "RATE_LIMIT_LOGIN": "8 per minute",
    "LOG_LEVEL": "WARNING",
    # never send real e-mail from tests, even when backend/.env has Gmail / Brevo settings
    # (an empty value here wins over .env: python-dotenv does not override variables that already exist)
    "SMTP_HOST": "", "BREVO_API_KEY": "", "APP_URL": "", "REQUIRE_EMAIL_VERIFICATION": "0",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # backend/  (config, taxsync, app)
sys.path.insert(0, str(Path(__file__).resolve().parent))         # tests/    (shared helpers: test_api, tiny_models)
# ^ needed with pytest's importlib import mode or a tests/__init__.py, where test folders are not on sys.path
