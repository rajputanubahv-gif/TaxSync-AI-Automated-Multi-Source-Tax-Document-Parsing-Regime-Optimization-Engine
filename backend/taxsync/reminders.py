"""ITR deadline reminders: REMIND_DAYS_BEFORE days before each date in ITR_DEADLINES, every account that wants
reminders (Settings) gets one e-mail - once per deadline (the notifications table remembers who got it).
Runs a few times a day in the background when e-mail is set up; scripts/send_reminders.py runs it by hand."""
import logging
import threading
from datetime import date, datetime, timezone

from sqlalchemy import select

import config
from taxsync import mailer, notify
from taxsync.db.models import Notification, User
from taxsync.db.session import session_scope

log = logging.getLogger("taxsync.reminders")


def upcoming(today=None):
    """the deadlines inside the reminder window: [(iso_date, kind, days_left)]"""
    today = today or date.today()
    out = []
    for d, kind in config.ITR_DEADLINES:
        left = (date.fromisoformat(d) - today).days
        if 0 <= left <= config.REMIND_DAYS_BEFORE:
            out.append((d, kind, left))
    return out


def next_deadline(today=None):
    today = today or date.today()
    future = sorted((d, k) for d, k in config.ITR_DEADLINES if date.fromisoformat(d) >= today)
    return future[0] if future else None


def send_due(today=None, dry_run=False):
    """send every reminder that is due and not sent yet; returns [(email, deadline)]"""
    if not dry_run and mailer.delivery() != "email":
        return []
    sent = []
    for d, kind, _ in upcoming(today):
        with session_scope() as s:
            done = set(s.scalars(select(Notification.user_id).where(Notification.kind == "deadline",
                                                                     Notification.key == d)))
            users = s.scalars(select(User).where(User.deadline_reminders.is_(True))).all()
            for u in users:
                if u.id in done or (config.REQUIRE_EMAIL_VERIFICATION and not u.email_verified):
                    continue
                if not dry_run:
                    notify.deadline_reminder(u, d, kind, config.APP_URL or None)
                    s.add(Notification(user_id=u.id, kind="deadline", key=d, sent_at=datetime.now(timezone.utc)))
                sent.append((u.email, d))
    if sent and not dry_run:
        log.info("sent %d ITR deadline reminder(s)", len(sent))
    return sent


def start_reminder_thread(every_seconds=6 * 3600):
    stop = threading.Event()

    def loop():
        stop.wait(60)                                    # let the server start first
        while not stop.is_set():
            try:
                send_due()
            except Exception:
                log.exception("reminder run failed")
            stop.wait(every_seconds)

    threading.Thread(target=loop, name="reminders", daemon=True).start()
    return stop
