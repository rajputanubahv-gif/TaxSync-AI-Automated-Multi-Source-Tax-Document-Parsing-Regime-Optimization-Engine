"""Job status: a single read, or a live Server-Sent-Events stream that ends when the job finishes.

GET /api/jobs/<id>          {status, stage, progress, ...}
GET /api/jobs/<id>/events   text/event-stream; one 'data:' line per change, comment pings keep it open
"""
import json
import time

from flask import Blueprint, Response, jsonify, stream_with_context

from taxsync.api.common import ApiError, check_id, current_user_id, limiter, login_required
from taxsync.db.models import Job
from taxsync.db.session import session_scope

bp = Blueprint("jobs", __name__, url_prefix="/api/jobs")
MAX_STREAM_SECONDS = 15 * 60


def _job_dict(job_id, user_id):
    with session_scope() as s:
        j = s.get(Job, job_id)
        if j is None or j.user_id != user_id:
            return None
        return j.to_dict()


@bp.get("/<job_id>")
@login_required
def job(job_id):
    d = _job_dict(check_id(job_id, "job"), current_user_id())
    if d is None:
        raise ApiError("job not found", 404)
    return jsonify(d)


@bp.get("/<job_id>/events")
@login_required
@limiter.exempt
def events(job_id):
    uid = current_user_id()
    first = _job_dict(check_id(job_id, "job"), uid)
    if first is None:
        raise ApiError("job not found", 404)

    def stream():
        last, started, ping = None, time.time(), time.time()
        while time.time() - started < MAX_STREAM_SECONDS:
            d = _job_dict(job_id, uid)
            if d is None:
                yield "event: gone\ndata: {}\n\n"
                return
            key = (d["status"], d["stage"], d["progress"])
            if key != last:
                last = key
                yield f"data: {json.dumps(d)}\n\n"
            if d["status"] in ("done", "failed"):
                return
            if time.time() - ping > 15:
                ping = time.time()
                yield ": ping\n\n"
            time.sleep(0.4)

    return Response(stream_with_context(stream()), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
