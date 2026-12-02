"""Engine, sessions and small data helpers shared by the API and the worker."""
import hashlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

import config
from taxsync.db.models import AuditLog, Case, Document, Job, User

_sqlite = config.DATABASE_URL.startswith("sqlite")
engine = create_engine(config.DATABASE_URL, pool_pre_ping=True, future=True,
                       connect_args={"check_same_thread": False, "timeout": 30} if _sqlite else {})

if _sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")       # ON DELETE CASCADE
        cur.execute("PRAGMA journal_mode=WAL")      # API and worker thread can read/write at the same time
        cur.close()

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope():
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


# ------------------------------------------------------------------ users
def get_user_by_email(s, email):
    return s.scalar(select(User).where(User.email == email.strip().lower()))


# ------------------------------------------------------------------ cases
def create_case(s, user_id, user_inputs=None):
    c = Case(user_id=user_id, user_inputs=user_inputs or {}, assessment_year=config.ASSESSMENT_YEAR)
    s.add(c)
    s.flush()
    return c


def get_case_for_user(s, case_id, user_id):
    c = s.get(Case, case_id)
    return c if c is not None and c.user_id == user_id else None


def list_cases(s, user_id, limit=20):
    return list(s.scalars(select(Case).where(Case.user_id == user_id).order_by(Case.created_at.desc()).limit(limit)))


def add_document(s, case, filename, sha256, record_json, stored_file=None):
    dt = record_json.get("doc_type_detail") or {}
    d = Document(case=case, filename=filename, sha256=sha256, doc_type=record_json["doc_type"],
                 doc_type_confidence=dt.get("confidence"), pages=record_json.get("pages", 1),
                 record=record_json, stored_file=stored_file)
    s.add(d)
    s.flush()
    return d


def save_result(s, case, result_json, status):
    case.cross_checks = result_json.get("cross_checks", [])
    case.tax_result = result_json.get("tax")
    case.status = status


def expired_cases(s, hours):
    limit = datetime.now(timezone.utc) - timedelta(hours=hours)
    return list(s.scalars(select(Case).where(Case.created_at < limit)))


# ------------------------------------------------------------------ audit
def ip_hash(ip):
    return hashlib.sha256(f"{config.SECRET_KEY}:{ip}".encode()).hexdigest()[:16] if ip else None


def audit(s, action, user_id=None, case_id=None, ip=None, detail=None):
    s.add(AuditLog(action=action, user_id=user_id, case_id=case_id, ip_hash=ip_hash(ip),
                   detail=(detail or "")[:200] or None))


__all__ = ["engine", "SessionLocal", "session_scope", "get_user_by_email", "create_case", "get_case_for_user",
           "list_cases", "add_document", "save_result", "expired_cases", "audit", "Job", "Document", "Case", "User"]
