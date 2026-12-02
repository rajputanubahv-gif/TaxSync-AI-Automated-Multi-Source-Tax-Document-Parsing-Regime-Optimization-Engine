"""Sends the app's e-mails. Two ways, both set in .env:
  SMTP (Gmail etc.):  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM
  Brevo HTTPS API:    BREVO_API_KEY + SMTP_FROM (a sender verified in Brevo) - for hosts that block SMTP ports
Without either, development mode prints the message in the backend window instead (production: logs an error
and sends nothing - a reset link must never end up in a log file)."""
import json
import logging
import smtplib
import ssl
import sys
import threading
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

import config

log = logging.getLogger("taxsync.mail")
BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def delivery():
    return "email" if config.EMAIL_READY else ("console" if not config.IS_PROD else "none")


def provider():
    return "brevo" if config.BREVO_API_KEY else ("smtp" if config.SMTP_HOST else None)


def build(to, subject, body, html=None, sender=None):
    """a complete, normal-looking message: Date and Message-ID headers, plain text plus an HTML version.
    Spam filters score missing headers and text-only "click this link" mails higher."""
    sender = sender or config.SMTP_FROM
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg["Date"] = formatdate(localtime=True)
    domain = parseaddr(sender)[1].rpartition("@")[2] or "localhost"
    msg["Message-ID"] = make_msgid(domain=domain)
    msg["Auto-Submitted"] = "auto-generated"                 # an automatic mail (no auto-replies to it)
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def send_smtp(msg):
    if config.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(config.SMTP_HOST, 465, context=ssl.create_default_context(), timeout=15) as smtp:
            smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as smtp:
            if config.SMTP_STARTTLS:
                smtp.starttls(context=ssl.create_default_context())
            if config.SMTP_USER:
                smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
            smtp.send_message(msg)


def brevo_payload(to, subject, body, html=None):
    name, email = parseaddr(config.SMTP_FROM)
    out = {"sender": {"name": name or "TaxSync AI", "email": email}, "to": [{"email": to}], "subject": subject,
           "headers": {"Auto-Submitted": "auto-generated"}}
    if html:
        out["htmlContent"] = html          # Brevo takes one body type: the HTML version (the text one is in it)
    else:
        out["textContent"] = body
    return out


def send_brevo(to, subject, body, html=None):
    req = urllib.request.Request(BREVO_URL, data=json.dumps(brevo_payload(to, subject, body, html)).encode(),
                                 method="POST", headers={"api-key": config.BREVO_API_KEY, "accept": "application/json",
                                                         "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        if r.status >= 300:
            raise RuntimeError(f"Brevo answered {r.status}")


def _send(to, subject, body, html=None):
    try:
        if provider() == "brevo":
            send_brevo(to, subject, body, html)
        else:
            send_smtp(build(to, subject, body, html))
        log.info("e-mail sent: %s", subject)
    except Exception as e:                               # never crash the request because mail failed
        log.error("e-mail could not be sent (%s: %s)", type(e).__name__, e)


def send(to, subject, body, html=None):
    """in the background, so the answer takes the same time whether the account exists or not"""
    mode = delivery()
    if mode == "email":
        threading.Thread(target=_send, args=(to, subject, body, html), daemon=True).start()
    elif mode == "console":
        # print, not log: the log filter would mangle the link, and links must not land in log files
        print(f"\n===== e-mail (no e-mail set up, development mode) =====\nTo: {to}\nSubject: {subject}\n\n{body}\n"
              "======================================================\n", file=sys.stderr, flush=True)
    else:
        log.error("an e-mail was needed but neither SMTP_HOST nor BREVO_API_KEY is set - nothing was sent")
