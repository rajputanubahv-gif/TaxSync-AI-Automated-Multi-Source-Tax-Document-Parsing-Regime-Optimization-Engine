"""Logs corrections and turns them into training samples in the background.

log_corrections()   called by PUT /documents/<id> for every value the user really changed. Always records which
                    field was wrong and how sure the model had been (no personal data: used for monitoring).
                    Only when the user has the optional "model_improvement" consent is the row marked
                    "pending" and a training sample built from the stored file.
SampleWorker        one low-priority thread: stored file -> pages -> OCR -> labelled sample (encrypted in the DB).
                    Consent is checked again right before the sample is saved.

Correction.status:  logged      monitoring only (no consent, or a total like Form 16 amount_paid)
                    pending     waiting for the worker
                    ready       sample built - used by scripts/export_training_data.py
                    unaligned   the corrected value is not on the page - never used for training
                    no_file     the original file was already deleted (retention) - nothing to learn from
                    superseded  the document was read again since - the correction no longer applies
                    withdrawn   consent withdrawn - sample deleted
                    failed      the page could not be read
"""
import logging
import queue
import threading

from taxsync import metrics
from taxsync.db.models import Correction, Document, User
from taxsync.db.session import session_scope
from taxsync.serialize import from_jsonable

log = logging.getLogger("taxsync.training")
PURPOSE = "model_improvement"


def log_corrections(s, user_id, case_id, doc, changes):
    """changes: [(field, model_conf, model_source)] -> ids of corrections that need a sample.
    Correcting the same field again updates its row (one row per document and field)."""
    user = s.get(User, user_id)
    consent = bool(user and user.consent_now(PURPOSE))
    todo = []
    for field, conf, source in changes:
        row = s.query(Correction).filter_by(document_id=doc.id, field=field).one_or_none()
        if row is None:
            row = Correction(user_id=user_id, case_id=case_id, document_id=doc.id, doc_type=doc.doc_type,
                             field=field, model_conf=conf, source=source)
            s.add(row)
            metrics.CORRECTIONS.labels(doc.doc_type, field, source or "none").inc()
        is_field = "." not in field                       # "form16.amount_paid" is a total, not a word label
        row.status = "pending" if consent and is_field else "logged"
        row.sample = None
        s.flush()
        if row.status == "pending":
            todo.append(row.id)
    return todo


def withdraw_samples(user):
    """consent withdrawn: delete every sample (the anonymous 'which field was wrong' rows stay)"""
    n = 0
    for c in user.corrections:
        if c.sample is not None or c.status == "pending":
            n += c.sample is not None
            c.sample, c.status = None, "withdrawn"
    return n


class SampleWorker:
    def __init__(self, sync=False, ocr=None):
        self.sync = sync                                  # tests: build inside the request
        self.ocr = ocr
        self.q = queue.Queue()
        if not sync:
            threading.Thread(target=self._loop, name="sample-worker", daemon=True).start()

    def submit(self, ids):
        for cid in ids:
            if self.sync:
                self.run(cid)
            else:
                self.q.put(cid)

    def _loop(self):
        while True:
            cid = self.q.get()
            try:
                self.run(cid)
            except Exception:
                log.exception("training sample %s crashed", cid)

    def run(self, cid):
        from taxsync.ocr.engine import ocr_image
        from taxsync.ocr.pdf import load_pages
        from taxsync.storage import load_decrypted
        from taxsync.training.samples import build_sample

        with session_scope() as s:
            c = s.get(Correction, cid)
            if c is None or c.status != "pending":
                return
            user = s.get(User, c.user_id)
            if not (user and user.consent_now(PURPOSE)):
                c.status = "withdrawn"
                return
            doc = s.get(Document, c.document_id)
            if doc is None or not doc.stored_file:
                c.status = "no_file"
                return
            rec = from_jsonable(doc.record)
            if ((rec.get("fields") or {}).get(c.field) or {}).get("source") != "user":
                c.status = "superseded"
                return
            stored, filename, field = doc.stored_file, doc.filename, c.field

        try:
            pages = load_pages(load_decrypted(stored), filename)
            status, sample = build_sample(pages, rec, field, self.ocr or ocr_image, sample_id=cid)
        except Exception as e:
            log.warning("training sample %s: %s", cid, type(e).__name__)
            status, sample = "failed", None

        with session_scope() as s:
            c = s.get(Correction, cid)
            if c is None or c.status != "pending":        # deleted or withdrawn while we worked
                return
            user = s.get(User, c.user_id)
            if not (user and user.consent_now(PURPOSE)):
                c.status = "withdrawn"
                return
            c.status, c.sample = status, sample
        metrics.SAMPLES.labels(status).inc()
        log.info("training sample %s: %s", cid, status)
