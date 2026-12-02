"""API with a FAKE pipeline (no models, runs in seconds): auth, ownership, jobs, tax, report, security."""
import io
import itertools
import json
import time

import pytest

PDF = b"%PDF-1.4 fake"
H = {"X-Requested-With": "TaxSync"}
_ip = itertools.count(1)


class FakePipeline:
    classifier = object()

    def process_document(self, data, filename, doc_type=None, progress=None):
        for i in range(4):
            if progress:
                progress(f"step {i}", i / 4)
            time.sleep(0.01)
        return {"doc_type": doc_type or "form16", "file": filename, "pages": 1, "issues": [],
                "doc_type_detail": {"doc_type": doc_type or "form16", "confidence": 0.95, "uncertain": False},
                "fields": {"TAN": {"value": "ABCD12345E", "raw": "ABCD12345E", "conf": 0.9, "valid": True},
                           "CERT_NO": {"value": "C1", "raw": "C1", "conf": 0.9, "valid": True},
                           "EMPLOYER_NAME": {"value": "ACME", "raw": "ACME", "conf": 0.9, "valid": True},
                           "EMPLOYEE_PAN": {"value": "ABCPE1234F", "raw": "ABCPE1234F", "conf": 0.9, "valid": True}},
                "form16": {"amount_paid": "1500000.00", "tds_deducted": "90000.00", "tds_deposited": "90000.00"},
                "review": {"needed": False, "flags": []}}


@pytest.fixture(scope="module")
def app():
    from app import create_app
    return create_app(FakePipeline(), sync_jobs=True, background=False)


def client(app, email=None):
    c = app.test_client()
    c.environ_base["REMOTE_ADDR"] = f"10.0.0.{next(_ip)}"         # own rate-limit bucket per test client
    if email:
        r = c.post("/api/auth/register", json={"email": email, "password": "secret123", "consent": True})
        assert r.status_code == 201, r.get_json()
    return c


def upload(c, cid, *files):
    return c.post(f"/api/cases/{cid}/documents", headers=H, content_type="multipart/form-data",
                  data={"files": [(io.BytesIO(b), n) for b, n in files]})


def test_full_flow(app):
    c = client(app, "flow@test.in")
    cid = c.post("/api/cases", json={"user_inputs": {"80c": 150000}}, headers=H).get_json()["id"]
    r = upload(c, cid, (PDF, "f16.pdf"))
    assert r.status_code == 202 and r.get_json()["job"]["status"] == "done"
    doc = c.get(f"/api/cases/{cid}").get_json()["documents"][0]
    r = c.post(f"/api/cases/{cid}/calculate", headers=H).get_json()
    assert r["tax"]["new"]["total_tax"] == 97500 and r["tax"]["old"]["total_tax"] == 210600
    c.put(f"/api/cases/{cid}/documents/{doc['id']}", json={"form16": {"amount_paid": "1275000"}}, headers=H)
    assert c.post(f"/api/cases/{cid}/calculate", headers=H).get_json()["tax"]["new"]["total_tax"] == 0
    rep = c.get(f"/api/cases/{cid}/report")
    assert rep.status_code == 200 and rep.data.startswith(b"%PDF")
    assert c.delete(f"/api/cases/{cid}", headers=H).status_code == 200
    assert c.get(f"/api/cases/{cid}").status_code == 404


def test_login_logout_and_wrong_password(app):
    client(app, "login@test.in")
    c = client(app)
    assert c.post("/api/auth/login", json={"email": "login@test.in", "password": "wrong-pass"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "nobody@test.in", "password": "secret123"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "LOGIN@test.in", "password": "secret123"}).status_code == 200
    assert c.get("/api/auth/me").get_json()["user"]["email"] == "login@test.in"
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401
    assert client(app).post("/api/auth/register", json={"email": "login@test.in", "password": "secret123", "consent": True}).status_code == 409
    assert client(app).post("/api/auth/register", json={"email": "x@test.in", "password": "short"}).status_code == 400


def test_users_cannot_see_each_others_cases(app):
    a, b = client(app, "alice@test.in"), client(app, "bob@test.in")
    cid = a.post("/api/cases", json={}, headers=H).get_json()["id"]
    jid = upload(a, cid, (PDF, "f16.pdf")).get_json()["job"]["id"]
    for path in (f"/api/cases/{cid}", f"/api/cases/{cid}/deductions", f"/api/cases/{cid}/report", f"/api/jobs/{jid}"):
        assert b.get(path).status_code == 404, path
    assert upload(b, cid, (PDF, "x.pdf")).status_code == 404
    assert b.delete(f"/api/cases/{cid}", headers=H).status_code == 404
    assert a.get(f"/api/cases/{cid}").status_code == 200


def test_csrf_header_required_for_cookie_writes(app):
    c = client(app, "csrf@test.in")
    assert c.post("/api/cases", json={}).status_code == 403
    assert c.post("/api/cases", json={}, headers=H).status_code == 201


def test_bearer_token_for_scripts(app):
    from app import create_app  # noqa: F401
    from taxsync.api.common import make_token
    from taxsync.db.session import get_user_by_email, session_scope
    client(app, "script@test.in")
    with session_scope() as s:
        uid = get_user_by_email(s, "script@test.in").id
    c = client(app)
    r = c.post("/api/cases", json={}, headers={"Authorization": f"Bearer {make_token(uid)}"})
    assert r.status_code == 201                                     # no CSRF header needed with a bearer token
    assert c.get("/api/auth/me", headers={"Authorization": "Bearer not.a.token"}).status_code == 401


def test_rejects_fake_files_bad_inputs_and_duplicates(app):
    c = client(app, "files@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    assert upload(c, cid, (b"MZ...", "x.pdf")).status_code == 415
    assert upload(c, cid, (PDF, "x.exe")).status_code == 415
    assert upload(c, cid, *[(PDF + bytes([i]), f"{i}.pdf") for i in range(6)]).status_code == 400
    assert c.put(f"/api/cases/{cid}/inputs", json={"80c": "abc"}, headers=H).status_code == 400
    assert c.put(f"/api/cases/{cid}/inputs", json={"hack": 1}, headers=H).status_code == 400
    assert c.get("/api/cases/../../etc").status_code == 404
    assert upload(c, cid, (PDF, "a.pdf")).status_code == 202
    r = upload(c, cid, (PDF, "a-again.pdf"))
    assert r.status_code == 200 and r.get_json()["skipped"]


def test_login_rate_limit(app):
    c = client(app)
    codes = [c.post("/api/auth/login", json={"email": "rl@test.in", "password": "x" * 9}).status_code for _ in range(10)]
    assert codes[:8] == [401] * 8 and codes[-1] == 429


def test_personal_data_is_encrypted_in_the_database(app):
    from sqlalchemy import text
    from taxsync.db.session import engine
    c = client(app, "enc@test.in")
    cid = c.post("/api/cases", json={"user_inputs": {"80c": 123456}}, headers=H).get_json()["id"]
    upload(c, cid, (PDF, "Rahul_Sharma_form16.pdf"))
    with engine.connect() as conn:
        raw = " ".join(str(v) for row in conn.execute(text("select record, filename from documents")) for v in row)
        raw += " ".join(str(v) for row in conn.execute(text("select user_inputs from cases")) for v in row)
    for secret in ("ABCPE1234F", "Rahul_Sharma", "123456", "1500000"):
        assert secret not in raw
    assert c.get(f"/api/cases/{cid}").get_json()["documents"][0]["record"]["fields"]["EMPLOYEE_PAN"]["value"] == "ABCPE1234F"


def test_uploaded_files_are_encrypted_on_disk(app):
    import config
    c = client(app, "disk@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b" SECRET-MARK", "f.pdf"))
    files = list((config.UPLOAD_DIR / cid).iterdir())
    assert files and all(b"SECRET-MARK" not in f.read_bytes() and not f.read_bytes().startswith(b"%PDF") for f in files)


def test_retention_deletes_old_cases_and_files(app):
    from datetime import datetime, timedelta, timezone
    import config
    from taxsync.db.models import Case
    from taxsync.db.session import session_scope
    from taxsync.retention import purge_expired
    c = client(app, "old@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"old", "f.pdf"))
    with session_scope() as s:
        s.get(Case, cid).created_at = datetime.now(timezone.utc) - timedelta(hours=config.RETENTION_HOURS + 1)
    assert purge_expired() >= 1
    assert c.get(f"/api/cases/{cid}").status_code == 404
    assert not (config.UPLOAD_DIR / cid).exists()


def test_background_worker_reports_progress():
    """real worker thread (not sync): progress goes up and the SSE stream ends with 'done'"""
    from app import create_app
    app = create_app(FakePipeline(), sync_jobs=False, background=False)
    c = client(app, "async@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    job = upload(c, cid, (PDF + b"async", "f.pdf")).get_json()["job"]
    assert job["status"] in ("queued", "running", "done")
    events = [json.loads(line[6:]) for line in c.get(f"/api/jobs/{job['id']}/events").data.decode().splitlines()
              if line.startswith("data: ")]
    assert events[-1]["status"] == "done" and events[-1]["progress"] == 100
    assert c.get(f"/api/cases/{cid}").get_json()["documents"]
    assert c.post(f"/api/cases/{cid}/calculate", headers=H).status_code == 200


def test_health_docs_metrics_headers(app):
    c = client(app)
    h = c.get("/api/health")
    assert h.get_json()["models_loaded"] and h.headers["X-Frame-Options"] == "DENY"
    assert h.headers["Cache-Control"] == "no-store" and h.headers["X-Request-ID"]
    assert c.get("/api/docs").status_code == 200 and "/api/cases" in c.get("/api/openapi.json").get_json()["paths"]
    c.environ_base["REMOTE_ADDR"] = "127.0.0.1"
    assert b"taxsync_http_requests_total" in c.get("/metrics").data
    c.environ_base["REMOTE_ADDR"] = "203.0.113.9"
    assert c.get("/metrics").status_code == 403


def test_admin_audit_log(app):
    from taxsync.db.session import get_user_by_email, session_scope
    c = client(app, "admin@test.in")
    assert c.get("/api/admin/audit").status_code == 403
    with session_scope() as s:
        get_user_by_email(s, "admin@test.in").is_admin = True
    rows = c.get("/api/admin/audit").get_json()
    assert any(r["action"] == "register" for r in rows)
    assert all("@" not in (r["detail"] or "") for r in rows)          # no personal data in the audit log


def test_delete_account_removes_everything(app):
    c = client(app, "bye@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    assert c.delete("/api/auth/me", json={"password": "wrong"}, headers=H).status_code == 403
    assert c.delete("/api/auth/me", json={"password": "secret123"}, headers=H).status_code == 200
    c2 = client(app)
    assert c2.post("/api/auth/login", json={"email": "bye@test.in", "password": "secret123"}).status_code == 401
    from taxsync.db.models import Case
    from taxsync.db.session import session_scope
    with session_scope() as s:
        assert s.get(Case, cid) is None


def test_simulator_and_break_even(app):
    c = client(app, "sim@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"sim", "f16.pdf"))
    r = c.post(f"/api/cases/{cid}/simulate", json={}, headers=H).get_json()
    assert r["new"]["total_tax"] == 97500 and r["old"]["total_tax"] == 257400
    assert 543000 <= r["breakeven_deductions"] <= 543800          # hand-checked: 5,43,750
    assert len(r["curve"]) == 13 and r["curve"][0]["old"] == 257400
    r = c.post(f"/api/cases/{cid}/simulate", json={"salary": 1275000}, headers=H).get_json()
    assert r["new"]["total_tax"] == 0
    r = c.post(f"/api/cases/{cid}/simulate", json={"deductions": {"80c": 150000}, "hra_exempt": 200000}, headers=H).get_json()
    assert r["old"]["deductions"] == 150000
    assert c.post(f"/api/cases/{cid}/simulate", json={"salary": "lots"}, headers=H).status_code == 400
    assert len(c.post(f"/api/cases/{cid}/simulate", json={"points": 3}, headers=H).get_json()["curve"]) == 3
    assert c.post(f"/api/cases/{cid}/simulate", json={"points": 500}, headers=H).status_code == 400
    assert c.get(f"/api/cases/{cid}").get_json()["tax"] is None    # simulating never saves


def test_deduction_advice_says_when_nothing_needs_typing(app):
    c = client(app, "advice@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"advice", "f16.pdf"))
    adv = c.get(f"/api/cases/{cid}/deductions").get_json()["advice"]
    # 15 lakh salary, no deductions: the old regime needs ~5.4 lakh more, more than 80C + 80D + NPS allow
    assert adv["needed"] is False and adv["reason"] == "far" and adv["gap"] > adv["room"]
    c.put(f"/api/cases/{cid}/inputs", json={"age_band": "below_60", "80c": 150000, "80d": 25000, "80ccd_1b": 50000,
                                             "80e": 300000}, headers=H)
    adv = c.get(f"/api/cases/{cid}/deductions").get_json()["advice"]
    assert adv["needed"] is True and adv["reason"] in ("old_wins", "close")


def test_senior_citizen_calculation(app):
    c = client(app, "senior@test.in")
    cid = c.post("/api/cases", json={"user_inputs": {"age_band": "60_to_80"}}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"senior", "f16.pdf"))
    r = c.post(f"/api/cases/{cid}/calculate", headers=H)
    assert r.status_code == 200, r.get_json()
    young = client(app, "young@test.in")
    cid2 = young.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(young, cid2, (PDF + b"young", "f16.pdf"))
    old_young = young.post(f"/api/cases/{cid2}/calculate", headers=H).get_json()["tax"]["old"]["total_tax"]
    assert r.get_json()["tax"]["old"]["total_tax"] < old_young          # seniors: 3 lakh exemption in the old regime


def test_report_in_english_and_hindi(app):
    import pymupdf
    from reportlab.pdfbase import pdfmetrics
    from taxsync.reports.pdf_report import _fonts
    c = client(app, "report@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"report", "f16.pdf"))
    assert c.get(f"/api/cases/{cid}/report").status_code == 409          # calculate first
    c.post(f"/api/cases/{cid}/calculate", headers=H)
    en = c.get(f"/api/cases/{cid}/report")
    text = "".join(p.get_text() for p in pymupdf.open(stream=en.data, filetype="pdf"))
    assert en.status_code == 200 and "Summary" in text and "New tax regime" in text and "₹" in text
    hi = c.get(f"/api/cases/{cid}/report?lang=hi")
    assert hi.status_code == 200 and "hindi" in hi.headers["Content-Disposition"]
    if _fonts("hi")[2]:                                                  # HarfBuzz installed -> real Hindi
        assert "सारांश" in "".join(p.get_text() for p in pymupdf.open(stream=hi.data, filetype="pdf"))
    assert c.get(f"/api/cases/{cid}/report?lang=fr").status_code == 400


def _locked_pdf(password):
    import pymupdf
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Form 26AS test page")
    return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw="owner-" + password)


def test_password_protected_pdf(app):
    import pymupdf
    from taxsync.db.models import Job
    from taxsync.db.session import session_scope
    from taxsync.storage import load_decrypted
    c = client(app, "locked@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    locked = _locked_pdf("15081995")
    r = upload(c, cid, (locked, "26as.pdf"))
    assert r.status_code == 422 and r.get_json()["code"] == "password_required" and r.get_json()["files"] == ["26as.pdf"]
    r = c.post(f"/api/cases/{cid}/documents", headers=H, content_type="multipart/form-data",
               data={"files": [(io.BytesIO(locked), "26as.pdf")], "password": "01011990"})
    assert r.status_code == 422 and r.get_json()["code"] == "password_wrong"
    assert c.get(f"/api/cases/{cid}").get_json()["documents"] == []          # nothing stored while locked
    r = c.post(f"/api/cases/{cid}/documents", headers=H, content_type="multipart/form-data",
               data={"files": [(io.BytesIO(locked), "26as.pdf")], "password": "15081995"})
    assert r.status_code == 202, r.get_json()
    with session_scope() as s:
        stored = s.get(Job, r.get_json()["job"]["id"]).files[0]["stored"]
    opened = pymupdf.open(stream=load_decrypted(stored), filetype="pdf")
    assert not opened.needs_pass and "Form 26AS" in opened[0].get_text()   # kept unlocked (and encrypted at rest)


def test_tax_optimizer(app):
    c = client(app, "optimizer@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"optimizer", "f16.pdf"))
    r = c.get(f"/api/cases/{cid}/optimize").get_json()
    # 15 lakh salary, nothing claimed: old 2,57,400 vs new 97,500; even full 80C+NPS+80D room cannot flip it
    assert r["old_tax"] == 257400 and r["new_tax"] == 97500 and r["verdict"] == "new_still_better"
    sec = {x["section"]: x for x in r["sections"]}
    assert sec["80c"]["room"] == 150000 and sec["80c"]["saves_in_old"] == 46800          # 30% slab + 4% cess
    assert r["all_filled"]["tax_saved"] == 0 and r["flip"] is None
    # with a large HRA exemption the old regime can win once the room is used
    c.put(f"/api/cases/{cid}/inputs", json={"age_band": "below_60", "hra_exempt": 400000}, headers=H)
    r = c.get(f"/api/cases/{cid}/optimize").get_json()
    assert r["verdict"] in ("old_becomes_better", "already_old")
    if r["verdict"] == "old_becomes_better":
        assert 0 < r["flip"]["invest"] <= r["total_room"]


def test_hra_calculator_and_use_in_case(app):
    c = client(app, "hra@test.in")
    r = c.post("/api/tools/hra", json={"basic_da": 600000, "hra_received": 240000, "rent_paid": 300000, "city": "Mumbai"},
               headers=H).get_json()
    # least of 2,40,000 | 3,00,000 - 60,000 = 2,40,000 | 50% of 6,00,000 = 3,00,000
    assert r["exempt"] == 240000 and r["metro"] and r["pct"] == 50
    r = c.post("/api/tools/hra", json={"basic_da": 600000, "hra_received": 240000, "rent_paid": 180000, "metro": False},
               headers=H).get_json()
    assert r["exempt"] == 120000 and r["applies"] == "rent_minus_10pct" and r["taxable_hra"] == 120000
    assert c.post("/api/tools/hra", json={"basic_da": "abc"}, headers=H).status_code == 400
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"hra", "f16.pdf"))
    before = c.post(f"/api/cases/{cid}/calculate", headers=H).get_json()["tax"]["old"]["total_tax"]
    c.put(f"/api/cases/{cid}/inputs", json={"age_band": "below_60", "hra_exempt": 120000}, headers=H)
    tax = c.post(f"/api/cases/{cid}/calculate", headers=H).get_json()["tax"]
    assert tax["old"]["total_tax"] == before - 37440                                     # 1.2 lakh x 30% x 1.04
    assert any("HRA calculator" in i["source"] for i in tax["inputs_used"])


def test_register_needs_consent(app):
    c = client(app)
    r = c.post("/api/auth/register", json={"email": "noconsent@test.in", "password": "secret123"})
    assert r.status_code == 400 and r.get_json()["code"] == "consent_required"


def test_two_step_login(app):
    import time
    import pyotp
    c = client(app, "totp@test.in")
    setup = c.post("/api/auth/2fa/setup", headers=H).get_json()
    assert setup["qr"].startswith("data:image/svg+xml;base64,") and setup["uri"].startswith("otpauth://totp/")
    totp = pyotp.TOTP(setup["secret"])
    assert c.post("/api/auth/2fa/enable", json={"code": "000000"}, headers=H).status_code == 400
    r = c.post("/api/auth/2fa/enable", json={"code": totp.now()}, headers=H).get_json()
    assert r["enabled"] and len(r["recovery_codes"]) == 8
    recovery = r["recovery_codes"]
    c2 = client(app)
    r = c2.post("/api/auth/login", json={"email": "totp@test.in", "password": "secret123"})
    assert r.status_code == 200 and r.get_json()["two_factor"] and "taxsync_session" not in r.headers.get("Set-Cookie", "")
    ticket = r.get_json()["ticket"]
    assert c2.post("/api/auth/login/2fa", json={"ticket": ticket, "code": "123456"}).status_code == 401
    # the code used to enable is spent: the next login needs the next 30-second code (or a recovery code)
    r = c2.post("/api/auth/login/2fa", json={"ticket": ticket, "code": recovery[0]})
    assert r.status_code == 200 and c2.get("/api/auth/me").get_json()["user"]["two_factor"]
    c3 = client(app)
    t3 = c3.post("/api/auth/login", json={"email": "totp@test.in", "password": "secret123"}).get_json()["ticket"]
    assert c3.post("/api/auth/login/2fa", json={"ticket": t3, "code": recovery[0]}).status_code == 401   # used up
    code = totp.at(int(time.time()) + 30)                                   # next step (clock drift allowed)
    assert c3.post("/api/auth/login/2fa", json={"ticket": t3, "code": code}).status_code == 200
    assert c3.post("/api/auth/login/2fa", json={"ticket": t3, "code": code}).status_code == 401             # no replay
    assert c3.post("/api/auth/2fa/disable", json={"password": "secret123", "code": recovery[1]}, headers=H).status_code == 200
    assert client(app).post("/api/auth/login", json={"email": "totp@test.in", "password": "secret123"}).get_json()["user"]


def test_dpdp_notice_consent_export_and_erasure(app):
    import json as _json
    assert "Grievance" in client(app).get("/api/privacy/notice").get_json()["contact"]
    assert client(app).get("/api/privacy/notice?lang=hi").get_json()["title"] == "गोपनीयता सूचना"
    c = client(app, "dpdp@test.in")
    st = c.get("/api/me/consents").get_json()
    assert st["current"] == {"processing": True, "model_improvement": False} and len(st["history"]) == 2
    assert c.put("/api/me/consents", json={"model_improvement": True}, headers=H).get_json()["current"]["model_improvement"]
    assert c.put("/api/me/consents", json={"processing": False}, headers=H).status_code == 400
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"dpdp", "f16.pdf"))
    r = c.get("/api/me/data")
    data = _json.loads(r.data)
    assert "attachment" in r.headers["Content-Disposition"] and data["account"]["email"] == "dpdp@test.in"
    assert data["cases"][0]["documents"][0]["record"]["fields"]["EMPLOYEE_PAN"]["value"] == "ABCPE1234F"   # decrypted
    assert len(data["consents"]) == 3 and any(a["action"] == "upload" for a in data["security_log"])
    r = c.delete("/api/auth/me", json={"password": "secret123"}, headers=H).get_json()
    assert r["deleted"] and r["report"]["cases"] == 1 and r["report"]["documents"] == 1 and r["report"]["consent_records"] == 3
    assert client(app).post("/api/auth/login", json={"email": "dpdp@test.in", "password": "secret123"}).status_code == 401


def test_history_list_shows_document_counts(app):
    c = client(app, "history@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"hist", "f16.pdf"))
    rows = c.get("/api/cases").get_json()
    row = next(x for x in rows if x["id"] == cid)
    assert row["document_count"] == 1 and row["doc_types"] == ["form16"] and "documents" not in row


def test_page_image_for_viewer(app):
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Form 16 test page")
    real_pdf = doc.tobytes()
    c = client(app, "viewer@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (real_pdf, "real.pdf"))
    d = c.get(f"/api/cases/{cid}").get_json()["documents"][0]
    r = c.get(f"/api/cases/{cid}/documents/{d['id']}/pages/0")
    assert r.status_code == 200 and r.mimetype == "image/jpeg" and r.data[:2] == b"\xff\xd8"
    assert c.get(f"/api/cases/{cid}/documents/{d['id']}/pages/5").status_code == 404
    other = client(app, "viewer2@test.in")
    assert other.get(f"/api/cases/{cid}/documents/{d['id']}/pages/0").status_code == 404
