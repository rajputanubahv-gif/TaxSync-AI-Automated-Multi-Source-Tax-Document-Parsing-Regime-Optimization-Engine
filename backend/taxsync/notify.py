"""The e-mails TaxSync AI sends, each as plain text + HTML (a complete, ordinary message is less likely to be
marked as spam). Links the user needs (reset, verification) also work without e-mail in development: the
mailer prints them in the backend window. Notices (login alert, documents ready, password changed, deadline
reminder) are only sent when real e-mail is set up - printing them would just fill the window.

Privacy: no amounts, PAN or other tax data in any e-mail - only that something happened, and a link."""
import html
import re
from datetime import date, datetime, timedelta, timezone

import config
from taxsync import mailer

FOOT = "You received this e-mail because of your TaxSync AI account."


def _when(dt=None):
    tz = timezone(timedelta(minutes=config.MAIL_TZ_MINUTES))
    dt = (dt or datetime.now(timezone.utc)).astimezone(tz)
    return f"{dt.day} {dt:%b %Y}, {dt.strftime('%I:%M %p').lstrip('0')} {config.MAIL_TZ_NAME}"   # 31 Oct 2026, 1:23 AM IST


def device(user_agent):
    """'Chrome on Windows' from a User-Agent header (just enough to recognise your own device)"""
    ua = user_agent or ""
    browser = next((name for pat, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                                          ("Chrome/", "Chrome"), ("Safari/", "Safari")) if pat in ua), None)
    system = next((name for pat, name in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"),
                                         ("iPad", "iPad"), ("Mac OS", "Mac"), ("Linux", "Linux")) if pat in ua), None)
    if browser and system:
        return f"{browser} on {system}"
    return browser or system or "an unknown device"


def _page(title, paragraphs, button=None, after=None, foot=FOOT):
    """the shared HTML layout; paragraphs are plain text (escaped here), **x** becomes bold"""
    def para(p, small=False):
        p = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(p))
        style = "margin:0 0 16px;font-size:13px;color:#57534e" if small else "margin:0 0 16px"
        return f'<p style="{style}">{p}</p>'
    body = "".join(para(p) for p in paragraphs)
    if button:
        label, link = button
        href = html.escape(link, quote=True)
        body += (f'<p style="margin:4px 0 20px"><a href="{href}" style="display:inline-block;background:#1c1917;'
                 f'color:#ffffff;text-decoration:none;padding:11px 20px;border-radius:6px;font-weight:600">'
                 f'{html.escape(label)}</a></p>'
                 f'<p style="margin:0 0 16px;font-size:13px;color:#57534e">If the button does not work, copy this '
                 f'link into your browser:<br><span style="word-break:break-all">{href}</span></p>')
    body += "".join(para(p, small=True) for p in (after or []))
    return (f'<!doctype html><html><body style="margin:0;padding:24px;background:#f5f5f4;'
            f'font-family:Segoe UI,Arial,sans-serif;color:#1c1917;line-height:1.5">'
            f'<div style="max-width:520px;margin:0 auto;background:#ffffff;border:1px solid #e7e5e4;'
            f'border-radius:8px;padding:28px">'
            f'<p style="margin:0 0 16px;font-size:18px;font-weight:600">TaxSync AI</p>'
            f'<p style="margin:0 0 12px">Hello,</p>{body}</div>'
            f'<p style="max-width:520px;margin:12px auto 0;font-size:12px;color:#78716c">{html.escape(foot)}</p>'
            f'</body></html>')


def _text(paragraphs, link=None, after=None, foot=FOOT):
    parts = ["Hello,"] + [p.replace("**", "") for p in paragraphs]
    if link:
        parts.append(link)
    parts += [p.replace("**", "") for p in (after or [])]
    return "\n\n".join(parts) + f"\n\nTaxSync AI\n{foot}"


# ------------------------------------------------------------------ links the user needs
def reset_mail(email, link):
    m = config.RESET_MINUTES
    paras = [f"We received a request to reset the password of your TaxSync AI account (**{email}**).",
             f"To choose a new password, use the link below within {m} minutes."]
    after = ["The link works only once. If you did not ask for this, you can ignore this e-mail - "
             "your password will not change."]
    foot = 'You received this e-mail because someone entered this address on the TaxSync AI "Forgot password" page.'
    return _text(paras, link, after, foot), _page("Reset your password", paras, ("Choose a new password", link), after, foot)


def send_reset(email, link):
    mailer.send(email, "Reset your TaxSync AI password", *reset_mail(email, link))


def verify_mail(email, link):
    h = config.VERIFY_HOURS
    paras = [f"Welcome to TaxSync AI. Please confirm that **{email}** is your e-mail address.",
             f"Open the link below within {h} hours. After that you can log in."]
    after = ["If you did not create a TaxSync AI account, ignore this e-mail - the account stays locked "
             "and nobody can log in with it."]
    foot = "You received this e-mail because this address was used to create a TaxSync AI account."
    return _text(paras, link, after, foot), _page("Confirm your e-mail", paras, ("Confirm my e-mail", link), after, foot)


def send_verify(email, link):
    mailer.send(email, "Confirm your e-mail for TaxSync AI", *verify_mail(email, link))


# ------------------------------------------------------------------ notices (only with real e-mail)
def _notice(to, subject, paras, button=None, after=None):
    if mailer.delivery() != "email":
        return False
    mailer.send(to, subject, _text(paras, button[1] if button else None, after),
                _page(subject, paras, button, after))
    return True


def login_alert(user, user_agent, base_url=None):
    paras = [f"There was a new login to your TaxSync AI account (**{user.email}**) on {_when()} "
             f"from {device(user_agent)}.",
             "If this was you, there is nothing to do."]
    after = ["If it was not you: reset your password at once (\"Forgot password?\" on the login page). "
             "That also logs out every other device. You can turn these e-mails off in Settings."]
    return _notice(user.email, "New login to your TaxSync AI account", paras,
                   ("Open TaxSync AI", base_url) if base_url else None, after)


def password_changed(user, base_url=None):
    paras = [f"The password of your TaxSync AI account (**{user.email}**) was changed on {_when()}.",
             "All other devices were logged out."]
    after = ['If you did not do this, use "Forgot password?" on the login page right away to set a new one.']
    return _notice(user.email, "Your TaxSync AI password was changed", paras,
                   ("Open TaxSync AI", base_url) if base_url else None, after)


def documents_ready(user, read, failed, base_url):
    word = "document" if read == 1 else "documents"
    paras = [f"TaxSync AI has finished reading your {read} {word}."
             + (f" {failed} file(s) could not be read." if failed else ""),
             "Open the app to check the numbers and compare the old and new regime."]
    after = ["For your privacy this e-mail contains no amounts. Documents are deleted automatically after "
             f"{config.RETENTION_HOURS} hours. You can turn these e-mails off in Settings."]
    return _notice(user.email, "Your documents are ready - TaxSync AI", paras,
                   ("Open my calculation", base_url) if base_url else None, after)


DEADLINE_TEXT = {
    "due": ("the due date to file your income tax return (ITR-1) for AY 2026-27 (FY 2025-26)",
            "Filing on time avoids the late fee and interest, and a refund is paid only after you file."),
    "belated": ("the last date to file a belated income tax return for AY 2026-27 (FY 2025-26)",
                "A late fee under section 234F applies: Rs 1,000 if total income is up to Rs 5 lakh, Rs 5,000 "
                "above that (none if income is below the basic exemption limit). After this date the return "
                "can no longer be filed normally."),
}


def deadline_mail(email, deadline, kind, base_url=None):
    d = date.fromisoformat(deadline)
    what, why = DEADLINE_TEXT.get(kind, DEADLINE_TEXT["due"])
    paras = [f"A reminder: **{d.day} {d:%B %Y}** is {what}.", why,
             "TaxSync AI can read your Form 16, Form 26AS and bank statement and prepare an ITR-1 draft."]
    after = ["Already filed? Then you can ignore this e-mail. You can turn reminders off in Settings."]
    subject = f"ITR reminder: last date {d.day} {d:%B %Y}"
    return subject, _text(paras, base_url, after), _page(subject, paras, ("Open TaxSync AI", base_url) if base_url else None, after)


def deadline_reminder(user, deadline, kind, base_url=None):
    if mailer.delivery() != "email":
        return False
    subject, text, page = deadline_mail(user.email, deadline, kind, base_url)
    mailer.send(user.email, subject, text, page)
    return True
