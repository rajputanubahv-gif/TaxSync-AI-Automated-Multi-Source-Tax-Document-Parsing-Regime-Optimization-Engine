"""TaxSync AI backend.

Laptop:      python app.py      (Flask dev server, http://127.0.0.1:5000)
Production:  python serve.py    (waitress, multi-threaded) - or Docker, see docker-compose.yml
API docs:    http://127.0.0.1:5000/api/docs
"""
import config  # noqa: F401  (must be first: .env, keys, TF log level)

import hashlib
import base64
import logging
import re
import time
import uuid

from flask import Flask, g, jsonify, request, send_from_directory
from flask_cors import CORS

from taxsync import metrics
from taxsync.api import auth_routes, case_routes, job_routes, privacy_routes, system_routes
from taxsync.api.common import limiter, register_error_handlers
from taxsync.db.migrate import run_migrations
from taxsync.jobs import JobRunner
from taxsync.logging_setup import request_id, setup_logging
from taxsync.reminders import start_reminder_thread
from taxsync.retention import start_retention_thread
from taxsync.training.worker import SampleWorker

log = logging.getLogger("taxsync.http")


def _inline_script_hashes(index_html: str):
    """CSP hashes for the inline <script> blocks of the built frontend (so no 'unsafe-inline' is needed)"""
    out = []
    for body in re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", index_html, re.S):
        out.append("'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'")
    return " ".join(out)


def create_app(pipeline=None, sync_jobs=False, background=True):
    """pipeline: inject a (fake) pipeline for tests; otherwise the real models load in the background."""
    setup_logging()
    run_migrations()
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = (config.MAX_UPLOAD_MB * config.MAX_FILES_PER_UPLOAD + 1) * 1024 * 1024
    app.json.sort_keys = False
    CORS(app, resources={r"/api/*": {"origins": config.CORS_ORIGINS}}, supports_credentials=True)
    limiter.init_app(app)
    register_error_handlers(app)

    runner = JobRunner(pipeline=pipeline, sync=sync_jobs)
    app.config["JOBS"] = runner
    runner.start(load_models=config.LOAD_MODELS and background)
    app.config["SAMPLES"] = SampleWorker(sync=sync_jobs)          # corrections -> training samples (with consent)
    if background:
        start_retention_thread()
        if config.EMAIL_READY:
            start_reminder_thread()                                   # ITR deadline e-mails

    for bp in (system_routes.bp, auth_routes.bp, case_routes.bp, job_routes.bp, privacy_routes.bp):
        app.register_blueprint(bp)

    # ---------------------------------------------------------------- request id, timing, metrics, headers
    @app.before_request
    def _start():
        g.t0 = time.perf_counter()
        g.request_id = (request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12])[:40]
        request_id.set(g.request_id)

    dist = config.FRONTEND_DIST
    index = dist / "index.html"
    script_hashes = _inline_script_hashes(index.read_text(encoding="utf-8")) if index.exists() else ""
    page_csp = ("default-src 'self'; script-src 'self' " + script_hashes + "; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

    @app.after_request
    def _finish(resp):
        endpoint = request.url_rule.rule if request.url_rule else "unmatched"
        ms = (time.perf_counter() - g.get("t0", time.perf_counter())) * 1000
        resp.headers["X-Request-ID"] = g.get("request_id", "-")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if config.IS_PROD:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.path.startswith("/api/") and request.path != "/api/docs":
            resp.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            resp.headers["Cache-Control"] = "no-store"
        elif resp.mimetype == "text/html":
            resp.headers.setdefault("Content-Security-Policy", page_csp)
        if endpoint != "/api/jobs/<job_id>/events":
            metrics.HTTP_REQUESTS.labels(request.method, endpoint, str(resp.status_code)).inc()
            metrics.HTTP_LATENCY.labels(endpoint).observe(ms / 1000)
        if not request.path.startswith(("/assets/", "/metrics")) and request.path != "/api/health":
            log.info("%s %s -> %s (%.0f ms)", request.method, request.path, resp.status_code, ms,
                     extra={"method": request.method, "path": request.path, "status": resp.status_code, "ms": round(ms)})
        return resp

    # ---------------------------------------------------------------- the built frontend (npm run build)
    if index.exists():
        @app.get("/")
        @app.get("/<path:path>")
        @limiter.exempt
        def frontend(path=""):
            if path.startswith("api/"):
                return jsonify({"error": "not found"}), 404
            if path and (dist / path).is_file():
                return send_from_directory(dist, path, max_age=31536000 if path.startswith("assets/") else 0)
            return send_from_directory(dist, "index.html", max_age=0)
    else:
        @app.get("/")
        def root():
            return jsonify({"service": "TaxSync AI backend", "docs": "/api/docs", "health": "/api/health",
                            "frontend": "run 'npm run dev' in frontend/ (or 'npm run build' to serve it from here)"})

    log.info("TaxSync AI backend ready (%s mode, database %s)", config.ENV, config.DATABASE_URL.split(":")[0])
    return app


if __name__ == "__main__":
    create_app().run(host=config.HOST, port=config.PORT, debug=False, threaded=True)
