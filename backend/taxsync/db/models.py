"""Database tables (SQLAlchemy 2.0) - same code for SQLite (laptop) and PostgreSQL (server).

users      login accounts (scrypt password hashes)
cases      one tax calculation of one user
documents  one uploaded file and its structured record          (record + filename encrypted)
jobs       background processing of an upload, with live progress (file list encrypted)
audit_log  who did what and when - no personal data in it
Everything personal (PAN, names, salary, deductions, results) is stored encrypted (EncryptedJSON/Text).
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from taxsync.db.types import EncryptedJSON, EncryptedText


def now():
    return datetime.now(timezone.utc)


def new_id():
    return uuid.uuid4().hex


def iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:                               # SQLite returns naive datetimes
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    totp_secret: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recovery_codes: Mapped[list | None] = mapped_column(EncryptedJSON, nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    # part of every login token: +1 on a password change / reset / "log out everywhere" ends all other sessions
    session_version: Mapped[int] = mapped_column(Integer, default=0)
    login_alerts: Mapped[bool] = mapped_column(Boolean, default=True)          # e-mail on every new login
    notify_done: Mapped[bool] = mapped_column(Boolean, default=True)           # e-mail when documents are read
    deadline_reminders: Mapped[bool] = mapped_column(Boolean, default=True)    # e-mail before ITR deadlines
    cases: Mapped[list["Case"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    notifications: Mapped[list["Notification"]] = relationship(cascade="all, delete-orphan")
    consents: Mapped[list["Consent"]] = relationship(cascade="all, delete-orphan",
                                                     order_by=lambda: (Consent.at, Consent.id))
    corrections: Mapped[list["Correction"]] = relationship(cascade="all, delete-orphan")

    def consent_now(self, purpose):
        """the user's current choice for one purpose (the newest consent row wins; no row = not given)"""
        granted = False
        for c in self.consents:
            if c.purpose == purpose:
                granted = c.granted
        return granted

    def to_dict(self):
        return {"id": self.id, "email": self.email, "is_admin": self.is_admin, "created_at": iso(self.created_at),
                "two_factor": bool(self.totp_enabled), "email_verified": bool(self.email_verified),
                "emails": {"login_alerts": bool(self.login_alerts), "notify_done": bool(self.notify_done),
                           "deadline_reminders": bool(self.deadline_reminders)}}


class Case(Base):
    __tablename__ = "cases"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    assessment_year: Mapped[str] = mapped_column(String(7), default="2026-27")
    status: Mapped[str] = mapped_column(String(20), default="uploaded")       # uploaded / processing / review / done
    user_inputs: Mapped[dict] = mapped_column(EncryptedJSON, default=dict)
    cross_checks: Mapped[list] = mapped_column(EncryptedJSON, default=list)
    tax_result: Mapped[dict | None] = mapped_column(EncryptedJSON, nullable=True)
    user: Mapped[User] = relationship(back_populates="cases")
    documents: Mapped[list["Document"]] = relationship(back_populates="case", cascade="all, delete-orphan",
                                                       order_by="Document.created_at")
    jobs: Mapped[list["Job"]] = relationship(back_populates="case", cascade="all, delete-orphan",
                                             order_by="Job.created_at")

    def to_dict(self, with_documents=True):
        d = {"id": self.id, "created_at": iso(self.created_at), "updated_at": iso(self.updated_at),
             "assessment_year": self.assessment_year, "status": self.status, "user_inputs": self.user_inputs or {},
             "cross_checks": self.cross_checks or [], "tax": self.tax_result,
             "document_count": len(self.documents), "doc_types": sorted({x.doc_type for x in self.documents})}
        if with_documents:
            d["documents"] = [x.to_dict() for x in self.documents]
            active = [j for j in self.jobs if j.status in ("queued", "running")]
            d["active_job"] = active[-1].to_dict() if active else None
        return d


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    filename: Mapped[str] = mapped_column(EncryptedText)                      # names often contain the person's name
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    doc_type: Mapped[str] = mapped_column(String(20))
    doc_type_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    pages: Mapped[int] = mapped_column(Integer, default=1)
    record: Mapped[dict] = mapped_column(EncryptedJSON)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    stored_file: Mapped[str | None] = mapped_column(String(255), nullable=True)   # encrypted copy, for 'reprocess'
    case: Mapped[Case] = relationship(back_populates="documents")

    def to_dict(self):
        return {"id": self.id, "filename": self.filename, "doc_type": self.doc_type,
                "doc_type_confidence": self.doc_type_confidence, "pages": self.pages, "edited": self.edited,
                "created_at": iso(self.created_at), "record": self.record}


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="upload")           # upload / reprocess
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)   # queued/running/done/failed
    stage: Mapped[str] = mapped_column(String(120), default="Waiting in the queue")
    progress: Mapped[int] = mapped_column(Integer, default=0)                 # 0-100
    files: Mapped[list] = mapped_column(EncryptedJSON, default=list)          # [{stored, filename, sha256, doc_type}]
    done_files: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict | None] = mapped_column(EncryptedJSON, nullable=True)   # {document_ids, skipped, errors}
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    app_url: Mapped[str | None] = mapped_column(String(200), nullable=True)   # for the link in the "ready" e-mail
    case: Mapped[Case] = relationship(back_populates="jobs")

    def to_dict(self):
        return {"id": self.id, "case_id": self.case_id, "kind": self.kind, "status": self.status,
                "stage": self.stage, "progress": self.progress, "total_files": len(self.files or []),
                "done_files": self.done_files, "result": self.result, "error": self.error,
                "created_at": iso(self.created_at), "started_at": iso(self.started_at),
                "finished_at": iso(self.finished_at)}


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(40))
    case_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(16), nullable=True)    # salted hash, not the IP itself
    detail: Mapped[str | None] = mapped_column(String(200), nullable=True)    # never personal data

    def to_dict(self):
        return {"ts": iso(self.ts), "user_id": self.user_id, "action": self.action, "case_id": self.case_id,
                "ip_hash": self.ip_hash, "detail": self.detail}


class Consent(Base):
    """DPDP Act 2023: what the user agreed to, under which notice, and when (every change is a new row)"""
    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(40))                 # processing / model_improvement
    granted: Mapped[bool] = mapped_column(Boolean)
    notice_version: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    def to_dict(self):
        return {"purpose": self.purpose, "granted": self.granted, "notice_version": self.notice_version, "at": iso(self.at)}


class Correction(Base):
    """A field the user corrected on the Review page. With consent it becomes a training sample
    (OCR words + boxes + labels of that page) for the next LayoutLMv3 / spaCy training run."""
    __tablename__ = "corrections"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(String(32))                   # no FK: the case is deleted after 24 h
    document_id: Mapped[str] = mapped_column(String(32))
    doc_type: Mapped[str] = mapped_column(String(20))
    field: Mapped[str] = mapped_column(String(40), index=True)
    model_conf: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)   # which model had produced the value
    status: Mapped[str] = mapped_column(String(12), default="logged")       # logged / pending / ready / unaligned / no_file
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    sample: Mapped[dict | None] = mapped_column(EncryptedJSON, nullable=True)

    def to_dict(self, with_sample=False):
        d = {"id": self.id, "doc_type": self.doc_type, "field": self.field, "model_conf": self.model_conf,
             "source": self.source, "status": self.status, "created_at": iso(self.created_at)}
        if with_sample:
            d["sample"] = self.sample
        return d


class ModelRun(Base):
    """model monitoring: how the models did on one document. Anonymous on purpose - no user, case or values -
    so it can be kept after the documents are deleted and is not personal data."""
    __tablename__ = "model_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    kind: Mapped[str] = mapped_column(String(12), default="upload")
    doc_type: Mapped[str] = mapped_column(String(20))
    doctype_conf: Mapped[float | None] = mapped_column(Float, nullable=True)
    doctype_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    doctype_uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    words: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fields_found: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fields_layout: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fields_spacy_only: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fields_agreed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    layout_conf_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    low_conf_fields: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_flags: Mapped[int | None] = mapped_column(Integer, nullable=True)
    partb_checks_ok: Mapped[int | None] = mapped_column(Integer, nullable=True)
    partb_checks_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    partb_read_from: Mapped[str | None] = mapped_column(String(40), nullable=True)
    failed: Mapped[bool] = mapped_column(Boolean, default=False)


class Notification(Base):
    """an e-mail that must go out only once per user (ITR deadline reminders). No content is stored."""
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "kind", "key", name="uq_notification_once"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(40))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
