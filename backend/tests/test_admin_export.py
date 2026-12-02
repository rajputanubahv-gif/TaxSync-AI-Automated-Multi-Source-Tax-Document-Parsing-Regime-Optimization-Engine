"""v11: admin user management, CSV / Excel export, "Why this result?" explanation."""
import io

from taxsync.db.models import User
from taxsync.db.session import session_scope
from taxsync.reports.export import rows

from test_api import H, PDF, app, client, upload  # noqa: F401  (app is the fixture)


def _make_admin(email):
    with session_scope() as s:
        s.query(User).filter(User.email == email).one().is_admin = True


def test_admin_users_list_and_delete(app):
    plain = client(app, "plainuser@test.in")
    assert plain.get("/api/admin/users").status_code == 403
    assert plain.post("/api/admin/users/delete", json={"ids": ["x"]}, headers=H).status_code == 403
    admin = client(app, "boss@test.in")
    _make_admin("boss@test.in")
    other_admin = client(app, "boss2@test.in")
    _make_admin("boss2@test.in")
    victim = client(app, "victim@test.in")
    cid = victim.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(victim, cid, (PDF, "f16.pdf"))

    listing = admin.get("/api/admin/users").get_json()
    by_mail = {u["email"]: u for u in listing["users"]}
    v = by_mail["victim@test.in"]
    assert v["cases"] == 1 and v["documents"] == 1 and "password_hash" not in v
    ids = [v["id"], by_mail["boss@test.in"]["id"], by_mail["boss2@test.in"]["id"], "0" * 32]
    r = admin.post("/api/admin/users/delete", json={"ids": ids}, headers=H).get_json()
    assert [d["email"] for d in r["deleted"]] == ["victim@test.in"]
    reasons = {s["id"]: s["reason"] for s in r["skipped"]}
    assert reasons[by_mail["boss@test.in"]["id"]] == "your own account"
    assert reasons[by_mail["boss2@test.in"]["id"]] == "an admin account" and reasons["0" * 32] == "not found"
    assert victim.get("/api/auth/me").status_code == 401                     # the deleted account is logged out
    assert other_admin.get("/api/auth/me").status_code == 200
    assert admin.post("/api/admin/users/delete", json={"ids": []}, headers=H).status_code == 400


def test_export_csv_and_xlsx(app):
    from openpyxl import load_workbook
    c = client(app, "xlsexport@test.in")
    cid = c.post("/api/cases", json={"user_inputs": {"80c": 150000}}, headers=H).get_json()["id"]
    assert c.get(f"/api/cases/{cid}/export?format=csv").status_code == 409            # nothing uploaded yet
    upload(c, cid, (PDF, "f16.pdf"))
    c.post(f"/api/cases/{cid}/calculate", headers=H)
    r = c.get(f"/api/cases/{cid}/export?format=csv")
    text = r.data.decode("utf-8-sig")
    assert r.status_code == 200 and r.mimetype == "text/csv" and "attachment" in r.headers["Content-Disposition"]
    assert text.startswith("Document,Type,Section,Item,Value") and "EMPLOYEE_PAN,ABCPE1234F" in text
    assert "Tax comparison" in text and "Total tax,210600,97500" in text
    x = c.get(f"/api/cases/{cid}/export?format=xlsx")
    wb = load_workbook(io.BytesIO(x.data))
    assert wb.sheetnames == ["Extracted values", "Tax comparison", "About"]
    values = [[cell.value for cell in row][:5] for row in wb["Extracted values"].iter_rows()]
    assert ["f16.pdf", "Form 16", "Form 16 Part A totals", "amount paid", 1500000] in values   # a real number
    assert c.get(f"/api/cases/{cid}/export?format=pdf").status_code == 400
    assert client(app, "notmine@test.in").get(f"/api/cases/{cid}/export").status_code == 404


def test_export_blocks_formulas():
    case = {"documents": [{"filename": "=cmd|' /C calc'!A0.pdf", "doc_type": "form16",
                           "record": {"fields": {"EMPLOYER_NAME": {"value": "=HYPERLINK(\"http://x\")", "conf": 0.9}}}}]}
    row = rows(case)[0]
    assert row[0].startswith("'=") and row[4].startswith("'=")


def test_explanation_matches_the_result(app):
    c = client(app, "why@test.in")
    cid = c.post("/api/cases", json={"user_inputs": {"80c": 150000}}, headers=H).get_json()["id"]
    upload(c, cid, (PDF, "f16.pdf"))
    tax = c.post(f"/api/cases/{cid}/calculate", headers=H).get_json()["tax"]
    steps = {s["code"]: s for s in tax["explain"]}
    assert [s["code"] for s in tax["explain"]][:5] == ["income", "standard", "deductions", "taxable", "slabs"]
    assert steps["income"]["salary"] == 1500000
    assert steps["standard"] == {"code": "standard", "new": 75000, "old": 50000, "exempt": 0, "ptax": 0}
    assert steps["deductions"]["old"] == 150000 and steps["deductions"]["sections"] == ["80c"]
    assert steps["result"] == {"code": "result", "old": 210600, "new": 97500, "winner": "new", "difference": 113100}


def test_admin_emails_setting(app, monkeypatch):
    import config
    monkeypatch.setattr(config, "ADMIN_EMAILS", {"hostadmin@test.in"})
    c = client(app, "HostAdmin@test.in")
    assert c.get("/api/auth/me").get_json()["user"]["is_admin"] is True
    assert client(app, "notlisted@test.in").get("/api/auth/me").get_json()["user"]["is_admin"] is False
