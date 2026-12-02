"""v11: change password, log out everywhere, tickets are not logins, e-mail verification, e-mail settings,
login alert, "documents ready" e-mail, ITR deadline reminders, Brevo payload."""
import re
from datetime import date, timedelta

import pyotp
import pytest

import config
from taxsync import mailer
from taxsync.db.models import Notification, User
from taxsync.db.session import session_scope

from test_api import H, PDF, app, client, upload  # noqa: F401  (app is the fixture)

MAIL = []


@pytest.fixture
def email_on(monkeypatch):
    """pretend real e-mail is set up and catch every message"""
    MAIL.clear()
    monkeypatch.setattr(mailer, "delivery", lambda: "email")
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, html=None: MAIL.append((to, subject, body, html)))
    return MAIL


def _uid(email):
    with session_scope() as s:
        return s.query(User).filter(User.email == email).one().id


def _second_device(app, email, password="secret123"):
    c = client(app)
    assert c.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200
    return c


# ------------------------------------------------------------------ sessions
def test_change_password_logs_out_other_devices(app):
    a = client(app, "change@test.in")
    b = _second_device(app, "change@test.in")
    assert b.get("/api/auth/me").status_code == 200
    bad = a.post("/api/auth/password/change", json={"current_password": "wrong-one", "new_password": "newpass123"}, headers=H)
    assert bad.status_code == 403 and bad.get_json()["code"] == "password_wrong"
    same = a.post("/api/auth/password/change", json={"current_password": "secret123", "new_password": "secret123"}, headers=H)
    assert same.status_code == 400 and same.get_json()["code"] == "password_same"
    ok = a.post("/api/auth/password/change", json={"current_password": "secret123", "new_password": "newpass123"}, headers=H)
    assert ok.status_code == 200 and ok.get_json()["changed"]
    assert a.get("/api/auth/me").status_code == 200            # this device: fresh cookie, still in
    assert b.get("/api/auth/me").status_code == 401            # the other device: out
    c = client(app)
    assert c.post("/api/auth/login", json={"email": "change@test.in", "password": "secret123"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "change@test.in", "password": "newpass123"}).status_code == 200


def test_logout_everywhere(app):
    a = client(app, "everywhere@test.in")
    b = _second_device(app, "everywhere@test.in")
    assert a.post("/api/auth/sessions/revoke", headers=H).get_json() == {"done": True}
    assert a.get("/api/auth/me").status_code == 200 and b.get("/api/auth/me").status_code == 401


def test_password_reset_ends_old_sessions(app, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, html=None: sent.append(body))
    a = client(app, "resetlogout@test.in")
    client(app).post("/api/auth/password/forgot", json={"email": "resetlogout@test.in"})
    token = re.search(r"\?reset=([\w.-]+)", sent[-1]).group(1)
    assert client(app).post("/api/auth/password/reset", json={"token": token, "password": "brand-new-1"}).status_code == 200
    assert a.get("/api/auth/me").status_code == 401


def test_tickets_and_links_are_not_logins(app, monkeypatch):
    """the 2-step ticket (password right, code not yet given) and a reset link must not work as a login token"""
    c = client(app, "ticket@test.in")
    secret = c.post("/api/auth/2fa/setup", headers=H).get_json()["secret"]
    c.post("/api/auth/2fa/enable", json={"code": pyotp.TOTP(secret).now()}, headers=H)
    ticket = client(app).post("/api/auth/login", json={"email": "ticket@test.in", "password": "secret123"}).get_json()["ticket"]
    assert client(app).get("/api/auth/me", headers={"Authorization": f"Bearer {ticket}"}).status_code == 401
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, html=None: sent.append(body))
    client(app).post("/api/auth/password/forgot", json={"email": "ticket@test.in"})
    reset = re.search(r"\?reset=([\w.-]+)", sent[-1]).group(1)
    assert client(app).get("/api/auth/me", headers={"Authorization": f"Bearer {reset}"}).status_code == 401


def test_deleted_account_token_stops_working(app):
    from taxsync.api.common import make_token
    c = client(app, "gone@test.in")
    token = make_token(_uid("gone@test.in"))
    assert client(app).get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    c.delete("/api/auth/me", json={"password": "secret123"}, headers=H)
    assert client(app).get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# ------------------------------------------------------------------ e-mail verification
def test_email_verification(app, monkeypatch):
    sent = []
    monkeypatch.setattr(config, "REQUIRE_EMAIL_VERIFICATION", True)
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, html=None: sent.append((to, subject, body)))
    c = client(app)
    r = c.post("/api/auth/register", json={"email": "Verify@Test.in", "password": "secret123", "consent": True})
    assert r.status_code == 201 and r.get_json()["verify"] is True and "user" not in r.get_json()
    assert c.get("/api/auth/me").status_code == 401                         # no session yet
    assert sent[-1][0] == "verify@test.in" and "Confirm" in sent[-1][1]
    login = client(app).post("/api/auth/login", json={"email": "verify@test.in", "password": "secret123"})
    assert login.status_code == 403 and login.get_json()["code"] == "email_unverified"
    wrong = client(app).post("/api/auth/login", json={"email": "verify@test.in", "password": "not-the-one"})
    assert wrong.status_code == 401                                         # wrong password says nothing more
    unknown = client(app).post("/api/auth/verify/resend", json={"email": "nobody@test.in"}).get_json()
    known = client(app).post("/api/auth/verify/resend", json={"email": "verify@test.in"}).get_json()
    assert unknown == known and len(sent) == 2                              # same answer, one more e-mail
    token = re.search(r"\?verify=([\w.-]+)", sent[-1][2]).group(1)
    assert client(app).post("/api/auth/verify", json={"token": "nonsense"}).get_json()["code"] == "verify_invalid"
    assert client(app).post("/api/auth/verify", json={"token": token}).get_json() == {"verified": True, "email": "verify@test.in"}
    ok = client(app).post("/api/auth/login", json={"email": "verify@test.in", "password": "secret123"})
    assert ok.status_code == 200 and ok.get_json()["user"]["email_verified"] is True


def test_existing_accounts_count_as_verified_and_reset_verifies(app, monkeypatch):
    client(app, "before@test.in")                         # made while verification was off
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, html=None: sent.append(body))
    client(app).post("/api/auth/password/forgot", json={"email": "before@test.in"})
    token = re.search(r"\?reset=([\w.-]+)", sent[-1]).group(1)
    client(app).post("/api/auth/password/reset", json={"token": token, "password": "brand-new-1"})
    with session_scope() as s:
        assert s.get(User, _uid("before@test.in")).email_verified is True


# ------------------------------------------------------------------ e-mail settings and notices
def test_email_settings(app):
    c = client(app, "settings@test.in")
    me = c.get("/api/auth/me").get_json()["user"]
    assert me["emails"] == {"login_alerts": True, "notify_done": True, "deadline_reminders": True}
    r = c.put("/api/auth/me/emails", json={"login_alerts": False, "deadline_reminders": False}, headers=H).get_json()
    assert r["user"]["emails"] == {"login_alerts": False, "notify_done": True, "deadline_reminders": False}
    assert c.put("/api/auth/me/emails", json={"spam": True}, headers=H).status_code == 400


def test_login_alert(app, email_on):
    client(app, "alert@test.in")
    email_on.clear()
    c = client(app)
    c.post("/api/auth/login", json={"email": "alert@test.in", "password": "secret123"},
           headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/130.0 Safari/537.36"})
    to, subject, body, page = email_on[-1]
    assert to == "alert@test.in" and "New login" in subject and "Chrome on Windows" in body and "<html>" in page
    c.put("/api/auth/me/emails", json={"login_alerts": False}, headers=H)
    email_on.clear()
    client(app).post("/api/auth/login", json={"email": "alert@test.in", "password": "secret123"})
    assert email_on == []


def test_documents_ready_email_has_no_amounts(app, email_on):
    c = client(app, "ready@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    email_on.clear()
    upload(c, cid, (PDF, "f16.pdf"))
    ready = [m for m in email_on if "ready" in m[1]]
    assert len(ready) == 1 and "1 document" in ready[0][2]
    assert "1500000" not in ready[0][2] and "ABCPE1234F" not in ready[0][2]     # no amounts, no PAN
    c.put("/api/auth/me/emails", json={"notify_done": False}, headers=H)
    email_on.clear()
    upload(c, cid, (PDF + b" 2", "f16b.pdf"))
    assert not [m for m in email_on if "ready" in m[1]]


def test_password_changed_notice(app, email_on):
    c = client(app, "notice@test.in")
    email_on.clear()
    c.post("/api/auth/password/change", json={"current_password": "secret123", "new_password": "newpass123"}, headers=H)
    assert any("password was changed" in m[1] for m in email_on)


# ------------------------------------------------------------------ deadline reminders
def test_deadline_reminders_once_per_deadline(app, email_on, monkeypatch):
    from taxsync import reminders
    soon = (date.today() + timedelta(days=5)).isoformat()
    far = (date.today() + timedelta(days=60)).isoformat()
    monkeypatch.setattr(config, "ITR_DEADLINES", [(soon, "belated"), (far, "due")])
    client(app, "remind@test.in")
    off = client(app, "noremind@test.in")
    off.put("/api/auth/me/emails", json={"deadline_reminders": False}, headers=H)
    email_on.clear()
    assert [d for d, _, _ in reminders.upcoming()] == [soon]                 # the far one is outside the window
    dry = reminders.send_due(dry_run=True)
    assert ("remind@test.in", soon) in dry and email_on == []
    sent = reminders.send_due()
    assert ("remind@test.in", soon) in sent and ("noremind@test.in", soon) not in sent
    mine = [m for m in email_on if m[0] == "remind@test.in"]
    assert len(mine) == 1 and "ITR reminder" in mine[0][1] and "234F" in mine[0][2]
    again = reminders.send_due()
    assert ("remind@test.in", soon) not in again                            # once only
    with session_scope() as s:
        assert s.query(Notification).filter(Notification.user_id == _uid("remind@test.in")).count() == 1


# ------------------------------------------------------------------ mail transports
def test_brevo_payload_and_send(monkeypatch):
    import io
    import json
    monkeypatch.setattr(config, "SMTP_FROM", "TaxSync AI <sender@example.in>")
    monkeypatch.setattr(config, "BREVO_API_KEY", "k-123")
    p = mailer.brevo_payload("to@test.in", "Subject", "text body", "<p>html</p>")
    assert p["sender"] == {"name": "TaxSync AI", "email": "sender@example.in"} and p["to"] == [{"email": "to@test.in"}]
    assert p["htmlContent"] == "<p>html</p>" and "textContent" not in p
    assert mailer.brevo_payload("to@test.in", "S", "only text")["textContent"] == "only text"
    seen = {}

    class Resp(io.BytesIO):
        status = 201

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout):
        seen.update(url=req.full_url, key=req.get_header("Api-key"), body=json.loads(req.data))
        return Resp(b"{}")

    monkeypatch.setattr(mailer.urllib.request, "urlopen", fake_urlopen)
    assert mailer.provider() == "brevo"
    mailer.send_brevo("to@test.in", "Subject", "text", "<p>x</p>")
    assert seen["url"] == mailer.BREVO_URL and seen["key"] == "k-123" and seen["body"]["subject"] == "Subject"
