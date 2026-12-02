"""Data retention: every 30 minutes, cases older than RETENTION_HOURS are deleted together with their
documents, jobs and encrypted files. Tax documents should not sit on a server longer than needed."""
import logging
import threading

import config
from taxsync import metrics
from taxsync.db.session import audit, expired_cases, session_scope
from taxsync.storage import delete_case_files

log = logging.getLogger("taxsync.retention")


def purge_expired(hours=None):
    hours = config.RETENTION_HOURS if hours is None else hours
    with session_scope() as s:
        old = expired_cases(s, hours)
        ids = [c.id for c in old]
        for c in old:
            audit(s, "retention_deleted", c.user_id, c.id, detail=f"older than {hours}h")
            s.delete(c)
    for cid in ids:
        delete_case_files(cid)
    if ids:
        metrics.RETENTION_DELETED.inc(len(ids))
        log.info("retention: deleted %d case(s) older than %dh", len(ids), hours)
    return len(ids)


def start_retention_thread(every_seconds=1800):
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                purge_expired()
            except Exception:
                log.exception("retention run failed")
            stop.wait(every_seconds)

    threading.Thread(target=loop, name="retention", daemon=True).start()
    return stop
