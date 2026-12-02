"""TaxSync AI - all settings in one place (values come from backend/.env or the environment).

TAXSYNC_ENV=development (default): runs on a laptop with zero setup - SQLite, and the secret keys are
generated once and saved into backend/.env automatically.
TAXSYNC_ENV=production: refuses to start unless SECRET_KEY and ENCRYPTION_KEY are set explicitly,
cookies are HTTPS-only and logs are JSON.

RASTER_DPI / OCR_CONFIG / OCR_LANG must stay IDENTICAL to the values used to build the training data,
otherwise the models see different OCR than in training.
"""
import base64
import os
import secrets
import shutil
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent            # .../TaxSync-AI/backend
ENV_FILE = BASE_DIR / ".env"
load_dotenv(ENV_FILE)

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")    # quieter TensorFlow (before it is imported anywhere)

ENV = os.getenv("TAXSYNC_ENV", "development").lower()
IS_PROD = ENV == "production"


def _flag(name, default):
    return os.getenv(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------- secrets
def _ensure_secrets():
    """Development: create SECRET_KEY / ENCRYPTION_KEY once and keep them in .env (losing ENCRYPTION_KEY
    makes stored documents unreadable, so it is never regenerated). Production: they must be provided."""
    missing = [k for k in ("SECRET_KEY", "ENCRYPTION_KEY") if not os.getenv(k)]
    if not missing:
        return
    if IS_PROD:
        raise RuntimeError(f"production needs {', '.join(missing)} in the environment / .env "
                           f"(generate with: python scripts/gen_keys.py)")
    new = {"SECRET_KEY": secrets.token_urlsafe(48),
           "ENCRYPTION_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()}
    with open(ENV_FILE, "a", encoding="utf-8") as f:
        f.write("\n# generated automatically for development - keep this file private, never commit it\n")
        for k in missing:
            f.write(f"{k}={new[k]}\n")
            os.environ[k] = new[k]


_ensure_secrets()
SECRET_KEY = os.environ["SECRET_KEY"]
# comma-separated: first key encrypts, all keys decrypt (key rotation without losing old data)
ENCRYPTION_KEYS = [k.strip() for k in os.environ["ENCRYPTION_KEY"].split(",") if k.strip()]

# ---------------------------------------------------------------- folders
MODELS_DIR = BASE_DIR / "models"
CNN_DIR = MODELS_DIR / "cnn"
LAYOUT_DIR = MODELS_DIR / "layoutlmv3"
SPACY_DIR = MODELS_DIR / "spacy_ner"
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", BASE_DIR / "uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", BASE_DIR.parent / "frontend" / "dist"))

# ---------------------------------------------------------------- OCR (same as training)
RASTER_DPI = 200
OCR_CONFIG = "--oem 1 --psm 6"
OCR_LANG = "eng"
TARGET_PAGE_WIDTH = 1654                              # A4 width at 200 DPI; photos/scans are resized to this


def _find_tesseract() -> str:
    env = os.getenv("TESSERACT_CMD")
    if env:
        return env
    win = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if Path(win).exists():
        return win
    return shutil.which("tesseract") or "tesseract"   # Linux / Docker


TESSERACT_CMD = _find_tesseract()

# ---------------------------------------------------------------- uploads
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "10"))
MAX_FILES_PER_UPLOAD = 5
MAX_PAGES = 10                                        # pages read per document
MAX_IMAGE_PIXELS = 40_000_000                         # refuse "decompression bomb" images
KEEP_UPLOADED_FILES = _flag("KEEP_UPLOADED_FILES", False)

# ---------------------------------------------------------------- database
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(BASE_DIR / 'taxsync.db').as_posix()}")

# ---------------------------------------------------------------- auth
JWT_HOURS = int(os.getenv("JWT_HOURS", "12"))
COOKIE_SECURE = _flag("COOKIE_SECURE", IS_PROD)       # HTTPS-only cookie in production
MIN_PASSWORD_LENGTH = 8
PRIVACY_NOTICE_VERSION = "2026-10"                          # bump when the notice text changes
GRIEVANCE_CONTACT = os.getenv("GRIEVANCE_CONTACT", "")      # DPDP grievance officer email / phone (set in .env)
TOTP_TICKET_MINUTES = 5                                     # time to type the 6-digit code after the password
RESET_MINUTES = 30                                          # a "forgot password" link works this long, and once
# e-mail for password reset links. Empty SMTP_HOST: in development the link is printed in the backend window.
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
SMTP_STARTTLS = _flag("SMTP_STARTTLS", True)                   # port 587 needs it; a local test server may not
# Cloud hosts often block SMTP ports (Hugging Face Spaces, Railway): send through Brevo's HTTPS API instead.
# The sender (SMTP_FROM) must be verified in Brevo.
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
APP_URL = os.getenv("APP_URL", "").rstrip("/")                  # e.g. https://taxsync.example.in (for the link)
EMAIL_READY = bool(SMTP_HOST or BREVO_API_KEY)
# new accounts must click a link in their e-mail before they can log in (default: on when e-mail is set up)
REQUIRE_EMAIL_VERIFICATION = _flag("REQUIRE_EMAIL_VERIFICATION", EMAIL_READY)
VERIFY_HOURS = 24                                               # the e-mail verification link works this long
# accounts that become admins when they log in (for hosted servers without a shell for scripts/make_admin.py)
ADMIN_EMAILS = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
# times in e-mails (India has no daylight saving, so a fixed offset is exact)
MAIL_TZ_NAME = os.getenv("MAIL_TZ_NAME", "IST")
MAIL_TZ_MINUTES = int(os.getenv("MAIL_TZ_MINUTES", "330"))
# ITR deadline reminders for AY 2026-27 (FY 2025-26): ITR-1 due date, then the belated-return date.
# Revised returns can be filed until 31 March 2027 (Budget 2026). Format: date:kind,date:kind
ITR_DEADLINES = [tuple(x.split(":", 1)) for x in
                 os.getenv("ITR_DEADLINES", "2026-07-31:due,2026-12-31:belated").split(",") if ":" in x]
REMIND_DAYS_BEFORE = int(os.getenv("REMIND_DAYS_BEFORE", "14"))

# ---------------------------------------------------------------- security
RETENTION_HOURS = int(os.getenv("RETENTION_HOURS", "24"))     # cases (and their files) older than this are deleted
RATE_LIMIT_DEFAULT = os.getenv("RATE_LIMIT_DEFAULT", "600 per hour")
RATE_LIMIT_LOGIN = os.getenv("RATE_LIMIT_LOGIN", "10 per minute")
RATE_LIMIT_UPLOAD = os.getenv("RATE_LIMIT_UPLOAD", "60 per hour")
RATE_LIMIT_STORAGE = os.getenv("RATE_LIMIT_STORAGE", "memory://")   # e.g. redis://localhost:6379 with several servers
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
METRICS_TOKEN = os.getenv("METRICS_TOKEN", "")        # empty: /metrics only answers requests from this machine

# ---------------------------------------------------------------- runtime
LOAD_MODELS = _flag("LOAD_MODELS", True)              # tests set 0 and inject a fake pipeline
# LayoutLMv3 runtime: auto = the ONNX file that scripts/export_layoutlm_onnx.py checked and recommended (faster on
# CPU), else PyTorch. torch / onnx / onnx-int8 force one of them.
LAYOUT_BACKEND = os.getenv("LAYOUT_BACKEND", "auto").lower()
LOG_FORMAT = os.getenv("LOG_FORMAT", "json" if IS_PROD else "text")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
HOST = os.getenv("HOST", "0.0.0.0" if IS_PROD else "127.0.0.1")
PORT = int(os.getenv("PORT", "5000"))

# ---------------------------------------------------------------- tax
ASSESSMENT_YEAR = "2026-27"                           # FY 2025-26
