"""ITR deadline reminders by hand (the server also sends them by itself a few times a day).

    python scripts/send_reminders.py                    send the reminders that are due today (once per account)
    python scripts/send_reminders.py --dry-run          only show who would get one
    python scripts/send_reminders.py --test you@gmail.com
                                                        send ONE sample reminder for the next deadline to that
                                                        account now (for a demo; nothing is recorded)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402
from taxsync import mailer, notify  # noqa: E402
from taxsync.reminders import next_deadline, send_due, upcoming  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="ITR deadline reminders")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", metavar="EMAIL")
    a = ap.parse_args()
    if mailer.delivery() != "email" and not a.dry_run:
        sys.exit("e-mail is not set up (SMTP_HOST or BREVO_API_KEY in backend\\.env) - nothing can be sent")
    print("deadlines:", ", ".join(f"{d} ({k})" for d, k in config.ITR_DEADLINES),
          f"| reminder window: {config.REMIND_DAYS_BEFORE} days before")

    if a.test:
        nd = next_deadline()
        if nd is None:
            sys.exit("no future deadline in ITR_DEADLINES")
        subject, text, page = notify.deadline_mail(a.test, nd[0], nd[1], config.APP_URL or None)
        mailer._send(a.test, subject, text, page)         # right now, not in the background
        print(f"sample reminder for {nd[0]} sent to {a.test} - check the inbox (and Spam)")
        return

    due = upcoming()
    if not due:
        nd = next_deadline()
        print("no deadline inside the window today" + (f" - next: {nd[0]} ({nd[1]})" if nd else ""))
        return
    sent = send_due(dry_run=a.dry_run)
    for email, d in sent:
        print(("would send" if a.dry_run else "sent"), d, "->", email)
    print(f"{len(sent)} reminder(s) {'to send' if a.dry_run else 'sent'}")


if __name__ == "__main__":
    main()
