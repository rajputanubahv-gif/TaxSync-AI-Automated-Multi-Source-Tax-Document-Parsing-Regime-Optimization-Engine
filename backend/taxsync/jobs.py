"""Background processing with live progress.

POST /documents only stores the (encrypted) files and creates a Job row, then returns at once.
ONE worker thread runs the models (they are CPU-heavy and not meant to run twice in parallel), writes
progress into the job row, and the browser follows it through /api/jobs/<id>/events (Server-Sent Events).
Models load in their own thread at start-up, so the server answers immediately; jobs wait until ready.
After a restart, unfinished jobs are picked up again (their files are still on disk).
"""
import logging
import queue
import threading
import time
from datetime import datetime, timezone

from sqlalchemy import select

import config
from taxsync import metrics, notify
from taxsync.db.models import Case, Document, Job, User
from taxsync.db.session import add_document, session_scope
from taxsync.monitoring import record_failure, record_run
from taxsync.ocr.pdf import DocumentError
from taxsync.serialize import to_jsonable
from taxsync.storage import delete_file, load_decrypted

log = logging.getLogger("taxsync.jobs")


class JobRunner:
    def __init__(self, pipeline=None, sync=False):
        self.pipeline = pipeline
        self.sync = sync                                  # tests: run jobs inside the request
        self.q = queue.Queue()
        self.ready = threading.Event()
        self.state, self.error = ("ready", None) if pipeline else ("loading", None)
        if pipeline:
            self.ready.set()
            metrics.MODELS_READY.set(1)

    # ------------------------------------------------------------------ start-up
    def start(self, load_models=True):
        if self.pipeline is None:
            if load_models:
                threading.Thread(target=self._load_models, name="model-loader", daemon=True).start()
            else:
                self.state = "disabled"
        if not self.sync:
            threading.Thread(target=self._loop, name="job-worker", daemon=True).start()
        self._recover()

    def _load_models(self):
        try:
            from taxsync.pipeline import Pipeline
            t0 = time.time()
            p = Pipeline()
            p.warm_up()
            self.pipeline, self.state = p, "ready"
            metrics.MODELS_READY.set(1)
            log.info("models loaded and warmed up in %.1fs", time.time() - t0)
        except Exception as e:                            # keep the API alive, report it on /api/health
            self.state, self.error = "failed", f"{type(e).__name__}: {e}"
            log.exception("model loading failed")
        finally:
            self.ready.set()

    def _recover(self):
        with session_scope() as s:
            stuck = list(s.scalars(select(Job).where(Job.status.in_(("queued", "running"))).order_by(Job.created_at)))
            for j in stuck:
                j.status, j.stage = "queued", "Waiting in the queue (server restarted)"
            ids = [j.id for j in stuck]
        for jid in ids:
            self.submit(jid)
        if ids:
            log.info("re-queued %d unfinished job(s)", len(ids))

    # ------------------------------------------------------------------ queue
    def submit(self, job_id):
        if self.sync:
            self._run(job_id)
        else:
            self.q.put(job_id)
            metrics.QUEUE.set(self.q.qsize())

    def queue_size(self):
        return self.q.qsize()

    def _loop(self):
        while True:
            jid = self.q.get()
            metrics.QUEUE.set(self.q.qsize())
            self.ready.wait()
            try:
                self._run(jid)
            except Exception:
                log.exception("job %s crashed", jid)
                self._finish(jid, "failed", {"document_ids": [], "errors": [{"error": "internal error"}]},
                             "internal error - see the server log")

    # ------------------------------------------------------------------ one job
    def _run(self, jid):
        with session_scope() as s:
            job = s.get(Job, jid)
            if job is None or job.status != "queued":
                return
            if self.pipeline is None:
                job.status, job.error = "failed", f"models not available ({self.error or self.state})"
                job.finished_at = datetime.now(timezone.utc)
                return
            job.status, job.started_at, job.stage, job.progress = "running", datetime.now(timezone.utc), "Starting", 1
            job.case.status = "processing"
            files, case_id, kind = list(job.files), job.case_id, job.kind

        t0 = time.time()
        n = len(files)
        writer = _ProgressWriter(jid)
        result = {"document_ids": [], "errors": []}
        for idx, f in enumerate(files):
            cb = lambda stage, frac, idx=idx: writer.update(  # noqa: E731
                f"File {idx + 1} of {n}: {stage}", int(100 * (idx + frac) / n), idx)
            try:
                data = load_decrypted(f["stored"])
                rec = self.pipeline.process_document(data, f["filename"], f.get("doc_type"), progress=cb)
            except DocumentError as e:
                result["errors"].append({"file": f["filename"], "error": str(e)})
                delete_file(f["stored"])
                continue
            except Exception as e:
                log.exception("reading a document failed")
                result["errors"].append({"file": f["filename"], "error": f"could not be read ({type(e).__name__})"})
                with session_scope() as s:
                    record_failure(s, kind)
                continue
            with session_scope() as s:
                record_run(s, rec, kind)                      # anonymous model-monitoring row
                case = s.get(Case, case_id)
                if case is None:                              # case deleted while we worked
                    return
                if kind == "reprocess":
                    doc = s.get(Document, f["document_id"])
                    if doc is not None:
                        doc.record, doc.doc_type, doc.edited = to_jsonable(rec), rec["doc_type"], True
                        doc.doc_type_confidence = rec["doc_type_detail"].get("confidence")
                        result["document_ids"].append(doc.id)
                else:
                    doc = add_document(s, case, f["filename"], f["sha256"], to_jsonable(rec), stored_file=f["stored"])
                    result["document_ids"].append(doc.id)
            metrics.DOCUMENTS.labels(rec["doc_type"]).inc()
        status = "done" if result["document_ids"] or not result["errors"] else "failed"
        self._finish(jid, status, result, None if status == "done" else "no file could be read")
        metrics.JOB_SECONDS.observe(time.time() - t0)
        log.info("job %s %s: %d document(s), %d error(s) in %.1fs", jid, status, len(result["document_ids"]),
                 len(result["errors"]), time.time() - t0)

    def _finish(self, jid, status, result, error):
        mail = None
        with session_scope() as s:
            job = s.get(Job, jid)
            if job is None:
                return
            job.status, job.result, job.error = status, result, error
            job.progress, job.stage = 100, "Finished" if status == "done" else "Failed"
            job.done_files = len(job.files or [])
            job.finished_at = datetime.now(timezone.utc)
            if job.case:
                job.case.status = "review"
            user = s.get(User, job.user_id)
            if job.kind == "upload" and user is not None and user.notify_done:
                mail = (user, len((result or {}).get("document_ids") or []), len((result or {}).get("errors") or []),
                        job.app_url or config.APP_URL or None)
        metrics.JOBS.labels(status).inc()
        if mail:                                          # after the commit: the documents really are there
            try:
                notify.documents_ready(*mail)
            except Exception:
                log.exception("could not send the 'documents ready' e-mail")


class _ProgressWriter:
    """writes progress at most ~3 times a second (and always when the stage text changes)"""

    def __init__(self, jid):
        self.jid, self.last, self.last_stage = jid, 0.0, None

    def update(self, stage, pct, done_files):
        now = time.time()
        if stage == self.last_stage and now - self.last < 0.35:
            return
        self.last, self.last_stage = now, stage
        with session_scope() as s:
            job = s.get(Job, self.jid)
            if job is not None:
                job.stage, job.progress, job.done_files = stage[:120], max(1, min(99, pct)), done_files
