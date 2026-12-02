"""Forgot password: same answer for every e-mail, link works once and expires, 2-step login stays on; server script."""
import re

import pyotp

from taxsync import mailer

from test_api import H, app, client  # noqa: F401  (app is the fixture)

SENT = []


def _capture(monkeypatch):
    SENT.clear()
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, html=None: SENT.append((to, body, html)))


def _token():
    return re.search(r"\?reset=([\w.-]+)", SENT[-1][1]).group(1)


def test_forgot_and_reset_password(app, monkeypatch):
    _capture(monkeypatch)
    client(app, "forgot@test.in")
    c = client(app)
    unknown = c.post("/api/auth/password/forgot", json={"email": "nobody@test.in"}).get_json()
    known = c.post("/api/auth/password/forgot", json={"email": "Forgot@Test.in"},
                   headers={"Origin": "http://localhost:5173"}).get_json()
    assert unknown == known and known["sent"] and len(SENT) == 1             # no hint which e-mails exist
    assert SENT[0][0] == "forgot@test.in" and "http://localhost:5173/?reset=" in SENT[0][1]
    token = _token()
    assert c.post("/api/auth/password/reset", json={"token": token, "password": "short"}).status_code == 400
    r = c.post("/api/auth/password/reset", json={"token": token, "password": "brand-new-pass"})
    assert r.status_code == 200 and r.get_json() == {"reset": True, "two_factor": False}
    again = c.post("/api/auth/password/reset", json={"token": token, "password": "another-pass1"})
    assert again.status_code == 400 and again.get_json()["code"] == "reset_invalid"        # works only once
    assert c.post("/api/auth/login", json={"email": "forgot@test.in", "password": "secret123"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "forgot@test.in", "password": "brand-new-pass"}).status_code == 200
    assert c.post("/api/auth/password/reset", json={"token": "nonsense", "password": "brand-new-pass"}).status_code == 400


def test_reset_mail_is_a_complete_message(app, monkeypatch):
    _capture(monkeypatch)
    client(app, "mailfmt@test.in")
    client(app).post("/api/auth/password/forgot", json={"email": "mailfmt@test.in"})
    to, text, page = SENT[-1]
    token = _token()
    assert token in text and f'href="http://localhost/?reset={token}"' in page   # same link in both versions
    msg = mailer.build(to, "Reset your TaxSync AI password", text, page, sender="TaxSync AI <app@gmail.com>")
    assert msg["Date"] and msg["Message-ID"].endswith("@gmail.com>")
    assert [p.get_content_type() for p in msg.iter_parts()] == ["text/plain", "text/html"]


def test_app_url_wins_so_the_link_opens_on_a_phone(app, monkeypatch):
    import config
    _capture(monkeypatch)
    client(app, "phone@test.in")
    c = client(app)
    c.post("/api/auth/password/forgot", json={"email": "phone@test.in"}, headers={"Origin": "http://localhost:5173"})
    assert "http://localhost:5173/?reset=" in SENT[-1][1]                    # no APP_URL: where the request came from
    monkeypatch.setattr(config, "APP_URL", "http://192.168.1.5:5000")
    c.post("/api/auth/password/forgot", json={"email": "phone@test.in"}, headers={"Origin": "http://localhost:5173"})
    assert "http://192.168.1.5:5000/?reset=" in SENT[-1][1]                  # APP_URL set: always that address


def test_reset_keeps_two_step_login(app, monkeypatch):
    _capture(monkeypatch)
    c = client(app, "forgot2fa@test.in")
    secret = c.post("/api/auth/2fa/setup", headers=H).get_json()["secret"]
    c.post("/api/auth/2fa/enable", json={"code": pyotp.TOTP(secret).now()}, headers=H)
    c.post("/api/auth/password/forgot", json={"email": "forgot2fa@test.in"})
    r = c.post("/api/auth/password/reset", json={"token": _token(), "password": "brand-new-pass"}).get_json()
    assert r["two_factor"] is True
    login = c.post("/api/auth/login", json={"email": "forgot2fa@test.in", "password": "brand-new-pass"}).get_json()
    assert login.get("two_factor") is True and "user" not in login               # the code is still needed


def test_reset_script_on_the_server(app):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from reset_password import reset
    client(app, "resetscript@test.in")
    reset("ResetScript@Test.in", "set-by-admin-1")
    c = client(app)
    assert c.post("/api/auth/login", json={"email": "resetscript@test.in", "password": "set-by-admin-1"}).status_code == 200
