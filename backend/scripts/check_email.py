"""Send one test e-mail with the SMTP settings from .env and say exactly what went wrong if it fails.

    python scripts/check_email.py you@gmail.com
"""
import smtplib
import ssl
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402
from taxsync.mailer import build, send_brevo  # noqa: E402

HINTS = {
    smtplib.SMTPAuthenticationError: "login refused. For Gmail, SMTP_PASSWORD must be an App password (16 letters, "
                                     "Google account -> Security -> 2-Step Verification -> App passwords), not your "
                                     "normal Gmail password. SMTP_USER must be the full Gmail address.",
    smtplib.SMTPSenderRefused: "the server does not accept SMTP_FROM - use the same address as SMTP_USER",
    smtplib.SMTPRecipientsRefused: "the receiving address was refused - check the spelling",
    TimeoutError: "no answer from the server - check SMTP_HOST / SMTP_PORT (Gmail: smtp.gmail.com, 587) and that "
                  "a firewall or college Wi-Fi does not block it (try a phone hotspot)",
    ConnectionRefusedError: "connection refused - wrong SMTP_HOST or SMTP_PORT",
    OSError: "network problem - check SMTP_HOST, SMTP_PORT and the internet connection",
}


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/check_email.py you@gmail.com")
    body = "Hello,\n\nIf you can read this, TaxSync AI can send password reset e-mails.\n\nTaxSync AI"
    if config.BREVO_API_KEY:                                   # HTTPS API instead of SMTP
        print(f"Brevo API, from {config.SMTP_FROM}")
        try:
            send_brevo(sys.argv[1], "TaxSync AI - test e-mail", body)
        except Exception as e:
            detail = e.read().decode(errors="replace")[:300] if hasattr(e, "read") else ""
            sys.exit(f"FAILED: {type(e).__name__}: {e} {detail}\nCheck BREVO_API_KEY and that SMTP_FROM is a sender "
                     "verified in Brevo (Senders, Domains & Dedicated IPs -> Senders).")
        print("sent - check the inbox (and the spam folder) of", sys.argv[1])
        return
    if not config.SMTP_HOST:
        sys.exit("SMTP_HOST is empty in backend\\.env - add the SMTP_ lines first")
    print(f"server {config.SMTP_HOST}:{config.SMTP_PORT}, user {config.SMTP_USER or '(none)'}, from {config.SMTP_FROM}")
    msg = build(sys.argv[1], "TaxSync AI - test e-mail", body)
    try:
        if config.SMTP_PORT == 465:
            smtp = smtplib.SMTP_SSL(config.SMTP_HOST, 465, context=ssl.create_default_context(), timeout=20)
        else:
            smtp = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20)
            if config.SMTP_STARTTLS:
                smtp.starttls(context=ssl.create_default_context())
        with smtp:
            if config.SMTP_USER:
                smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
            smtp.send_message(msg)
    except Exception as e:
        hint = next((h for cls, h in HINTS.items() if isinstance(e, cls)), "")
        sys.exit(f"FAILED: {type(e).__name__}: {e}\n{hint}")
    print("sent - check the inbox (and the spam folder) of", sys.argv[1])


if __name__ == "__main__":
    main()
