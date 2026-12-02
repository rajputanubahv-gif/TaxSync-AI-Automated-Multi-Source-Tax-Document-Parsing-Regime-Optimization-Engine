"""Things every endpoint shares: errors, the logged-in user, CSRF check, rate limiter."""
import functools
import re
from datetime import datetime, timedelta, timezone

import jwt
from flask import g, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from sqlalchemy import select

import config
from taxsync.db.models import User
from taxsync.db.session import session_scope

COOKIE = "taxsync_session"
CSRF_HEADER = "X-Requested-With"
ID_RE = re.compile(r"^[0-9a-f]{32}$")


class ApiError(Exception):
    def __init__(self, message, status=400, code=None, **extra):
        super().__init__(message)
        self.message, self.status, self.code, self.extra = message, status, code, extra


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def _api(e):
        body = {"error": e.message, **e.extra}
        if e.code:
            body["code"] = e.code
        return jsonify(body), e.status

    @app.errorhandler(413)
    def _too_big(_):
        return jsonify({"error": f"upload too large (max {config.MAX_UPLOAD_MB} MB per file, "
                                 f"{config.MAX_FILES_PER_UPLOAD} files)"}), 413

    @app.errorhandler(404)
    def _nf(_):
        return jsonify({"error": "not found"}), 404

    @app.errorhandler(405)
    def _method(_):
        return jsonify({"error": "method not allowed"}), 405

    @app.errorhandler(429)
    def _rate(e):
        return jsonify({"error": f"too many requests - limit is {e.description}. Try again in a minute."}), 429

    @app.errorhandler(500)
    def _err(_):
        return jsonify({"error": "internal error - see the server log", "request_id": g.get("request_id")}), 500


# ------------------------------------------------------------------ tokens
def make_token(user_id, session_version=0):
    """sv = the user's session version: a password change / reset or "log out everywhere" raises it in the
    database, and every token carrying the old number stops working at once (on every device)"""
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": user_id, "sv": int(session_version or 0), "iat": now,
                       "exp": now + timedelta(hours=config.JWT_HOURS)}, config.SECRET_KEY, algorithm="HS256")


def session_token(user):
    return make_token(user.id, user.session_version)


def app_url():
    """the address links in e-mails point to. APP_URL in .env wins, so a link asked for on the laptop
    (localhost) still opens on a phone or another computer; otherwise the address the request came from"""
    if config.APP_URL:
        return config.APP_URL
    origin = (request.headers.get("Origin") or "").rstrip("/")
    if origin and (origin in config.CORS_ORIGINS or origin == request.host_url.rstrip("/")):
        return origin
    return request.host_url.rstrip("/")


def set_session_cookie(resp, token):
    resp.set_cookie(COOKIE, token, max_age=config.JWT_HOURS * 3600, httponly=True, secure=config.COOKIE_SECURE,
                    samesite="Lax", path="/")
    return resp


def clear_session_cookie(resp):
    resp.delete_cookie(COOKIE, path="/", samesite="Lax", secure=config.COOKIE_SECURE, httponly=True)
    return resp


def current_user_id():
    """user id from the session cookie or an 'Authorization: Bearer <token>' header (scripts, Swagger)"""
    if "user_id" in g:
        return g.user_id
    token, via_cookie = None, False
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    elif request.cookies.get(COOKIE):
        token, via_cookie = request.cookies[COOKIE], True
    uid = None
    if token:
        try:
            claims = jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"], options={"require": ["exp", "sub"]})
            if claims.get("purpose") is None:                 # reset / verify / 2fa tickets are not logins
                uid = claims["sub"]
                with session_scope() as s:                   # account deleted, or logged out everywhere?
                    sv = s.scalar(select(User.session_version).where(User.id == uid))
                if sv is None or int(claims.get("sv", 0)) != sv:
                    uid = None
        except jwt.PyJWTError:
            uid = None
    g.user_id, g.via_cookie = uid, via_cookie
    return uid


def login_required(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        if not current_user_id():
            raise ApiError("please log in", 401)
        # CSRF: a browser only sends this header from our own pages (custom headers need CORS approval)
        if g.via_cookie and request.method not in ("GET", "HEAD", "OPTIONS") and not request.headers.get(CSRF_HEADER):
            raise ApiError(f"missing {CSRF_HEADER} header", 403)
        return fn(*a, **kw)
    return wrapper


def check_id(value, what="id"):
    if not ID_RE.match(value or ""):
        raise ApiError(f"{what} not found", 404)
    return value


def client_ip():
    return get_remote_address()


def _limit_key():
    uid = current_user_id()
    return f"user:{uid}" if uid else f"ip:{get_remote_address()}"


limiter = Limiter(key_func=_limit_key, default_limits=[config.RATE_LIMIT_DEFAULT],
                  storage_uri=config.RATE_LIMIT_STORAGE, headers_enabled=True)
