"""Accounts: register (with consent and e-mail verification), log in (optionally with a 6-digit code), log out,
who am I, forgot / reset / change password, log out everywhere, e-mail settings, 2-step login setup,
delete my account (with a report of what was deleted)."""
import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import jwt
from flask import Blueprint, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

import config
from taxsync import mailer, notify
from taxsync.api.common import (ApiError, app_url, clear_session_cookie, client_ip, current_user_id, limiter,
                                login_required, session_token, set_session_cookie)
from taxsync.db.models import Consent, User
from taxsync.db.session import audit, get_user_by_email, list_cases, session_scope
from taxsync.security import totp
from taxsync.storage import delete_case_files

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
log = logging.getLogger("taxsync.auth")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
_DUMMY_HASH = generate_password_hash("timing-equaliser")          # same work whether the email exists or not


def _password(value, name="password"):
    value = str(value or "")
    if len(value) < config.MIN_PASSWORD_LENGTH or len(value) > 200:
        raise ApiError(f"{name} must be at least {config.MIN_PASSWORD_LENGTH} characters")
    return value


def _email(value):
    email = str(value or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise ApiError("enter a valid email address")
    return email


def _credentials():
    body = request.get_json(silent=True) or {}
    return _email(body.get("email")), _password(body.get("password")), body


def _link_token(u, purpose, minutes, **extra):
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": u.id, "purpose": purpose, "iat": now, "exp": now + timedelta(minutes=minutes), **extra},
                      config.SECRET_KEY, algorithm="HS256")


def _read_link(token, purpose, bad):
    try:
        claims = jwt.decode(str(token or ""), config.SECRET_KEY, algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        raise bad
    if claims.get("purpose") != purpose:
        raise bad
    return claims


def _local_only(url):
    return (urlsplit(url).hostname or "") in ("localhost", "127.0.0.1", "::1")


def _link(path_query):
    base = app_url()
    if _local_only(base) and mailer.delivery() == "email":
        log.warning("e-mail link points to %s - it opens only on this computer. To open it on a phone or "
                    "another computer, set APP_URL=http://<this computer's IP>:%s in .env", base, config.PORT)
    return f"{base}/?{path_query}"


def _admin_by_config(u):
    if u.email in config.ADMIN_EMAILS and not u.is_admin:      # ADMIN_EMAILS in .env / host settings
        u.is_admin = True
        log.info("admin rights given to an account listed in ADMIN_EMAILS")


def _logged_in(u, body=None, status=200):
    """session cookie + the e-mail "new login" alert (if the user wants it and e-mail is set up)"""
    _admin_by_config(u)
    u.last_login_at = datetime.now(timezone.utc)
    if u.login_alerts:
        notify.login_alert(u, request.headers.get("User-Agent"), app_url())
    resp = jsonify(body or {"user": u.to_dict()})
    resp.status_code = status
    return set_session_cookie(resp, session_token(u))


# ------------------------------------------------------------------ register + e-mail verification
@bp.post("/register")
@limiter.limit(config.RATE_LIMIT_LOGIN)
def register():
    email, password, body = _credentials()
    if body.get("consent") is not True:                      # DPDP: clear, affirmative consent to the notice
        raise ApiError("please read the privacy notice and agree to it to create an account", code="consent_required")
    with session_scope() as s:
        if get_user_by_email(s, email):
            raise ApiError("an account with this email already exists - log in instead", 409)
        u = User(email=email, password_hash=generate_password_hash(password), email_verified=False)
        s.add(u)
        s.flush()
        s.add(Consent(user_id=u.id, purpose="processing", granted=True, notice_version=config.PRIVACY_NOTICE_VERSION))
        s.add(Consent(user_id=u.id, purpose="model_improvement", granted=bool(body.get("model_improvement")),
                      notice_version=config.PRIVACY_NOTICE_VERSION))
        audit(s, "register", u.id, ip=client_ip())
        if config.REQUIRE_EMAIL_VERIFICATION:              # no login until the link in the e-mail is opened
            notify.send_verify(u.email, _link(f"verify={_link_token(u, 'verify', config.VERIFY_HOURS * 60, email=u.email)}"))
            resp = jsonify({"verify": True, "email": u.email, "delivery": mailer.delivery(), "hours": config.VERIFY_HOURS})
            resp.status_code = 201
            return resp
        _admin_by_config(u)
        u.last_login_at = datetime.now(timezone.utc)
        resp = jsonify({"user": u.to_dict()})
        resp.status_code = 201
        return set_session_cookie(resp, session_token(u))


@bp.post("/verify")
@limiter.limit(config.RATE_LIMIT_LOGIN)
def verify_email():
    claims = _read_link((request.get_json(silent=True) or {}).get("token"), "verify",
                        ApiError("this link is invalid or has expired - log in to get a new one", 400, code="verify_invalid"))
    with session_scope() as s:
        u = s.get(User, claims["sub"])
        if u is None or claims.get("email") != u.email:
            raise ApiError("this link is invalid or has expired - log in to get a new one", 400, code="verify_invalid")
        if not u.email_verified:
            u.email_verified = True
            audit(s, "email_verified", u.id, ip=client_ip())
        return jsonify({"verified": True, "email": u.email})


@bp.post("/verify/resend")
@limiter.limit(config.RATE_LIMIT_LOGIN)
def resend_verification():
    """always the same answer, so nobody can find out which e-mails have an account"""
    email = _email((request.get_json(silent=True) or {}).get("email"))
    with session_scope() as s:
        u = get_user_by_email(s, email)
        if u is not None and not u.email_verified:
            notify.send_verify(u.email, _link(f"verify={_link_token(u, 'verify', config.VERIFY_HOURS * 60, email=u.email)}"))
            audit(s, "verify_resent", u.id, ip=client_ip())
    return jsonify({"sent": True, "delivery": mailer.delivery(), "hours": config.VERIFY_HOURS})


# ------------------------------------------------------------------ log in
def _ticket(u):
    return _link_token(u, "2fa", config.TOTP_TICKET_MINUTES, sv=u.session_version)


@bp.post("/login")
@limiter.limit(config.RATE_LIMIT_LOGIN)
def login():
    body = request.get_json(silent=True) or {}
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    with session_scope() as s:
        u = get_user_by_email(s, email) if email else None
        ok = check_password_hash(u.password_hash if u else _DUMMY_HASH, password)
        if not (u and ok):
            audit(s, "login_failed", u.id if u else None, ip=client_ip())
            raise ApiError("wrong email or password", 401)
        if config.REQUIRE_EMAIL_VERIFICATION and not u.email_verified:   # only said after a correct password
            raise ApiError("please confirm your e-mail first - open the link we sent you", 403,
                           code="email_unverified", email=u.email)
        if u.totp_enabled:                                   # password was right; now the 6-digit code
            audit(s, "login_password_ok", u.id, ip=client_ip())
            return jsonify({"two_factor": True, "ticket": _ticket(u)})
        audit(s, "login", u.id, ip=client_ip())
        return _logged_in(u)


@bp.post("/login/2fa")
@limiter.limit(config.RATE_LIMIT_LOGIN)
def login_second_step():
    body = request.get_json(silent=True) or {}
    claims = _read_link(body.get("ticket"), "2fa",
                        ApiError("the login took too long - enter your password again", 401, code="ticket_expired"))
    code = str(body.get("code", "")).strip()
    with session_scope() as s:
        u = s.get(User, claims["sub"])
        if u is None or not u.totp_enabled or claims.get("sv", 0) != u.session_version:
            raise ApiError("invalid login ticket", 401)
        step = totp.matching_step(u.totp_secret, code, u.totp_last_step)
        if step is not None:
            u.totp_last_step = step
        else:
            left = totp.use_recovery_code(u.recovery_codes, code)
            if left is None:
                audit(s, "login_2fa_failed", u.id, ip=client_ip())
                raise ApiError("that code is not right - use the current code from your authenticator app", 401,
                               code="code_wrong")
            u.recovery_codes = left
            audit(s, "recovery_code_used", u.id, ip=client_ip(), detail=f"{len(left)} left")
        audit(s, "login", u.id, ip=client_ip(), detail="2-step")
        return _logged_in(u)


# ------------------------------------------------------------------ forgot / reset / change password
def _pw_fingerprint(u):
    """changes whenever the password changes, so a reset link works only once"""
    return hashlib.sha256(u.password_hash.encode()).hexdigest()[:16]


@bp.post("/password/forgot")
@limiter.limit(config.RATE_LIMIT_LOGIN)
def forgot_password():
    """always the same answer, so nobody can find out which e-mails have an account"""
    email = _email((request.get_json(silent=True) or {}).get("email"))
    with session_scope() as s:
        u = get_user_by_email(s, email)
        if u is not None:
            token = _link_token(u, "reset", config.RESET_MINUTES, pw=_pw_fingerprint(u))
            notify.send_reset(u.email, _link(f"reset={token}"))
            audit(s, "password_reset_requested", u.id, ip=client_ip())
    return jsonify({"sent": True, "delivery": mailer.delivery(), "minutes": config.RESET_MINUTES})


@bp.post("/password/reset")
@limiter.limit(config.RATE_LIMIT_LOGIN)
def reset_password():
    body = request.get_json(silent=True) or {}
    password = _password(body.get("password"))
    bad = ApiError("this reset link is invalid or has expired - ask for a new one", 400, code="reset_invalid")
    claims = _read_link(body.get("token"), "reset", bad)
    with session_scope() as s:
        u = s.get(User, claims["sub"])
        if u is None or claims.get("pw") != _pw_fingerprint(u):      # already used (password changed since)
            raise bad
        u.password_hash = generate_password_hash(password)
        u.session_version += 1                                       # every device that was logged in is out
        u.email_verified = True                                      # the link proved the e-mail is theirs
        audit(s, "password_reset", u.id, ip=client_ip())
        # 2-step login stays on: the next login still asks for the code
        return jsonify({"reset": True, "two_factor": bool(u.totp_enabled)})


def _me(s):
    u = s.get(User, current_user_id())
    if u is None:
        raise ApiError("please log in", 401)
    return u


@bp.post("/password/change")
@login_required
@limiter.limit(config.RATE_LIMIT_LOGIN)
def change_password():
    """current + new password. This device stays logged in; every other device is logged out."""
    body = request.get_json(silent=True) or {}
    new = _password(body.get("new_password"), "the new password")
    with session_scope() as s:
        u = _me(s)
        if not check_password_hash(u.password_hash, str(body.get("current_password", ""))):
            audit(s, "password_change_failed", u.id, ip=client_ip())
            raise ApiError("your current password is wrong", 403, code="password_wrong")
        if check_password_hash(u.password_hash, new):
            raise ApiError("the new password must be different from the current one", code="password_same")
        u.password_hash = generate_password_hash(new)
        u.session_version += 1
        audit(s, "password_changed", u.id, ip=client_ip())
        notify.password_changed(u, app_url())
        return set_session_cookie(jsonify({"changed": True, "user": u.to_dict()}), session_token(u))


@bp.post("/sessions/revoke")
@login_required
def logout_everywhere():
    """log out every other device (phone, another browser) - this one gets a fresh session"""
    with session_scope() as s:
        u = _me(s)
        u.session_version += 1
        audit(s, "logout_everywhere", u.id, ip=client_ip())
        return set_session_cookie(jsonify({"done": True}), session_token(u))


@bp.post("/logout")
def logout():
    return clear_session_cookie(jsonify({"logged_out": True}))


@bp.get("/me")
@login_required
def me():
    with session_scope() as s:
        u = _me(s)
        cases = [{"id": c.id, "created_at": c.to_dict(False)["created_at"], "status": c.status,
                  "documents": len(c.documents), "has_result": c.tax_result is not None} for c in list_cases(s, u.id)]
        return jsonify({"user": u.to_dict(), "cases": cases, "retention_hours": config.RETENTION_HOURS,
                        "email_ready": mailer.delivery() == "email"})


EMAIL_SETTINGS = ("login_alerts", "notify_done", "deadline_reminders")


@bp.put("/me/emails")
@login_required
def email_settings():
    body = request.get_json(silent=True) or {}
    unknown = set(body) - set(EMAIL_SETTINGS)
    if unknown:
        raise ApiError(f"unknown setting(s): {', '.join(sorted(unknown))}")
    with session_scope() as s:
        u = _me(s)
        for k in EMAIL_SETTINGS:
            if k in body:
                setattr(u, k, bool(body[k]))
        audit(s, "email_settings", u.id, detail=",".join(f"{k}={int(getattr(u, k))}" for k in EMAIL_SETTINGS))
        return jsonify({"user": u.to_dict()})


# ------------------------------------------------------------------ 2-step login settings
@bp.post("/2fa/setup")
@login_required
def two_factor_setup():
    """new secret (not active until a code from the app is confirmed)"""
    with session_scope() as s:
        u = _me(s)
        if u.totp_enabled:
            raise ApiError("2-step login is already on", 409)
        u.totp_secret = totp.new_secret()
        uri = totp.provisioning_uri(u.totp_secret, u.email)
        return jsonify({"secret": u.totp_secret, "uri": uri, "qr": totp.qr_data_uri(uri)})


@bp.post("/2fa/enable")
@login_required
@limiter.limit(config.RATE_LIMIT_LOGIN)
def two_factor_enable():
    code = str((request.get_json(silent=True) or {}).get("code", ""))
    with session_scope() as s:
        u = _me(s)
        if u.totp_enabled:
            raise ApiError("2-step login is already on", 409)
        if not u.totp_secret:
            raise ApiError("start the setup first", 409)
        step = totp.matching_step(u.totp_secret, code)
        if step is None:
            raise ApiError("that code is not right - check the time on your phone and try the newest code", 400,
                           code="code_wrong")
        codes, hashes = totp.new_recovery_codes()
        u.totp_enabled, u.totp_last_step, u.recovery_codes = True, step, hashes
        audit(s, "2fa_enabled", u.id, ip=client_ip())
        return jsonify({"enabled": True, "recovery_codes": codes})       # shown once, never again


@bp.post("/2fa/disable")
@login_required
@limiter.limit(config.RATE_LIMIT_LOGIN)
def two_factor_disable():
    body = request.get_json(silent=True) or {}
    with session_scope() as s:
        u = _me(s)
        if not u.totp_enabled:
            raise ApiError("2-step login is not on", 409)
        if not check_password_hash(u.password_hash, str(body.get("password", ""))):
            raise ApiError("password is wrong", 403)
        code = str(body.get("code", ""))
        if totp.matching_step(u.totp_secret, code, u.totp_last_step) is None and \
                totp.use_recovery_code(u.recovery_codes, code) is None:
            raise ApiError("that code is not right", 400, code="code_wrong")
        u.totp_enabled, u.totp_secret, u.totp_last_step, u.recovery_codes = False, None, None, None
        audit(s, "2fa_disabled", u.id, ip=client_ip())
        return jsonify({"enabled": False})


# ------------------------------------------------------------------ delete everything
def erase_user(s, u):
    """delete an account with every case, document, stored file, consent record and training sample;
    returns what was deleted. Used by "delete my account" and by the admin user page."""
    report = {"account": u.email, "cases": len(u.cases), "documents": sum(len(c.documents) for c in u.cases),
              "stored_files": 0, "consent_records": len(u.consents),
              "training_samples": sum(1 for c in u.corrections if c.sample is not None),
              "correction_records": len(u.corrections)}
    for c in u.cases:
        report["stored_files"] += delete_case_files(c.id) or 0
    s.delete(u)
    return report


@bp.delete("/me")
@login_required
def delete_account():
    """DPDP right to erasure: deletes the account, every case, document, stored file, consent record and
    training sample, and says exactly what was deleted. The audit log keeps only anonymous security events."""
    password = str((request.get_json(silent=True) or {}).get("password", ""))
    with session_scope() as s:
        u = s.get(User, current_user_id())
        if u is None or not check_password_hash(u.password_hash, password):
            raise ApiError("password is wrong", 403)
        audit(s, "account_deleted", u.id, ip=client_ip())
        report = erase_user(s, u)
    report.update(deleted_at=datetime.now(timezone.utc).isoformat(),
                  kept="security log entries only (action and time, no personal data)")
    return clear_session_cookie(jsonify({"deleted": True, "report": report}))
