"""Health, API docs, metrics, audit log."""
from flask import Blueprint, Response, current_app, jsonify, request
from prometheus_client import generate_latest
from prometheus_client.exposition import CONTENT_TYPE_LATEST
from sqlalchemy import select, text

import config
from taxsync import metrics
from taxsync import mailer
from taxsync.api.common import ApiError, client_ip, current_user_id, limiter, login_required
from taxsync.api.openapi import DOCS_HTML, SPEC, VERSION
from taxsync.db.models import AuditLog, User, iso
from taxsync.db.session import audit, engine, session_scope
from taxsync.monitoring import model_report

bp = Blueprint("system", __name__)


@bp.get("/api/health")
@limiter.exempt
def health():
    runner = current_app.config["JOBS"]
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        db = "ok"
    except Exception:
        db = "down"
    body = {"status": "ok" if db == "ok" and runner.state != "failed" else "degraded", "version": VERSION,
            "env": config.ENV, "database": db, "database_engine": engine.dialect.name,
            "email": mailer.provider() or "not set up", "email_verification": config.REQUIRE_EMAIL_VERIFICATION,
            "models": runner.state, "models_loaded": runner.state == "ready",
            "queue": runner.queue_size(), "retention_hours": config.RETENTION_HOURS}
    layout = getattr(runner.pipeline, "layout", None)
    if layout is not None:
        body["layout_runtime"] = getattr(layout, "backend", "torch")      # torch or onnx (model.onnx / model.int8.onnx)
    if runner.error:
        body["models_error"] = runner.error
    return jsonify(body), 200 if body["status"] == "ok" else 503


@bp.get("/api/openapi.json")
@limiter.exempt
def openapi():
    return jsonify(SPEC)


@bp.get("/api/docs")
@limiter.exempt
def docs():
    r = Response(DOCS_HTML, mimetype="text/html")
    r.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://unpkg.com; "
                                            "style-src 'self' 'unsafe-inline' https://unpkg.com; img-src 'self' data: https://unpkg.com")
    return r


@bp.get("/metrics")
@limiter.exempt
def prometheus():
    token_ok = config.METRICS_TOKEN and request.headers.get("Authorization") == f"Bearer {config.METRICS_TOKEN}"
    local = request.remote_addr in ("127.0.0.1", "::1")
    if not (token_ok or (local and not config.METRICS_TOKEN)):
        raise ApiError("forbidden", 403)
    metrics.QUEUE.set(current_app.config["JOBS"].queue_size())
    return Response(generate_latest(metrics.REGISTRY), mimetype=CONTENT_TYPE_LATEST)


def _admin(s):
    u = s.get(User, current_user_id())
    if not (u and u.is_admin):
        raise ApiError("admins only", 403)
    return u


def _user_row(u):
    return {"id": u.id, "email": u.email, "is_admin": u.is_admin, "email_verified": bool(u.email_verified),
            "two_factor": bool(u.totp_enabled), "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at),
            "cases": len(u.cases), "documents": sum(len(c.documents) for c in u.cases),
            "corrections": len(u.corrections)}


@bp.get("/api/admin/users")
@login_required
def admin_users():
    """every account with counts - no tax data (documents stay encrypted and are not shown here)"""
    with session_scope() as s:
        me = _admin(s)
        users = s.scalars(select(User).order_by(User.created_at.desc())).all()
        return jsonify({"me": me.id, "users": [_user_row(u) for u in users]})


@bp.post("/api/admin/users/delete")
@login_required
def admin_delete_users():
    """{"ids": [...]} - deletes those accounts with all their data. Admins and your own account are skipped
    (delete your own account in Settings; remove admin rights with scripts/make_admin.py first)."""
    from taxsync.api.auth_routes import erase_user
    ids = (request.get_json(silent=True) or {}).get("ids")
    if not isinstance(ids, list) or not ids or len(ids) > 500:
        raise ApiError("send {\"ids\": [...]} with 1 to 500 account ids")
    deleted, skipped = [], []
    with session_scope() as s:
        me = _admin(s)
        for uid in dict.fromkeys(str(i) for i in ids):
            u = s.get(User, uid)
            if u is None:
                skipped.append({"id": uid, "reason": "not found"})
            elif u.id == me.id:
                skipped.append({"id": uid, "email": u.email, "reason": "your own account"})
            elif u.is_admin:
                skipped.append({"id": uid, "email": u.email, "reason": "an admin account"})
            else:
                report = erase_user(s, u)
                deleted.append({"id": uid, "email": report["account"], "cases": report["cases"],
                                "documents": report["documents"]})
                audit(s, "admin_deleted_user", me.id, ip=client_ip(), detail=f"1 account, {report['cases']} case(s)")
    return jsonify({"deleted": deleted, "skipped": skipped})


@bp.get("/api/admin/models")
@login_required
def model_monitoring():
    """how the models are doing: per document type, per field (corrections), per day, plus alerts"""
    days = min(90, max(1, request.args.get("days", 7, type=int)))
    with session_scope() as s:
        _admin(s)
        return jsonify(model_report(s, days))


@bp.get("/api/admin/audit")
@login_required
def audit_log():
    with session_scope() as s:
        _admin(s)
        limit = min(500, max(1, request.args.get("limit", 100, type=int)))
        rows = s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))
        return jsonify([r.to_dict() for r in rows])
