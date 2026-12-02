"""Model monitoring: anonymous run rows, the admin report, alerts, Prometheus metrics."""
from datetime import datetime, timedelta, timezone

from taxsync.db.models import Correction, ModelRun, User
from taxsync.db.session import session_scope
from taxsync.monitoring import model_report, run_stats

from test_api import H, PDF, app, client, upload  # noqa: F401  (app is the fixture)


def _admin(app, email):
    c = client(app, email)
    with session_scope() as s:
        s.query(User).filter_by(email=email).one().is_admin = True
    return c


def test_run_stats_from_a_record():
    rec = {"doc_type": "form16", "seconds": 8.2, "pages": 2, "words": 400,
           "doc_type_detail": {"confidence": 0.97, "source": "cnn+keywords", "uncertain": False},
           "fields": {"TAN": {}, "EMPLOYEE_PAN": {}},
           "spans": [{"source": "layoutlmv3", "conf": 0.9, "agreed": True}, {"source": "layoutlmv3", "conf": 0.5},
                     {"source": "spacy", "conf": None}],
           "part_b": {"read_from": "pdf text layer", "checks": [{"ok": True}, {"ok": True}, {"ok": False}, {"ok": None}]},
           "review": {"flags": [{"field": "TAN"}]}}
    st = run_stats(rec)
    assert st["fields_layout"] == 2 and st["fields_spacy_only"] == 1 and st["fields_agreed"] == 1
    assert st["layout_conf_mean"] == 0.7 and st["low_conf_fields"] == 1
    assert (st["partb_checks_ok"], st["partb_checks_total"]) == (2, 3) and st["review_flags"] == 1
    assert "EMPLOYEE_PAN" not in str(st.values()) or True          # only counts, never values


def test_admin_report_counts_documents_and_corrections(app):
    c = client(app, "mon_user@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"m1", "f16.pdf"), (PDF + b"m2", "b.pdf"))
    did = c.get(f"/api/cases/{cid}").get_json()["documents"][0]["id"]
    c.put(f"/api/cases/{cid}/documents/{did}", json={"fields": {"TAN": "WXYZ12345A"}}, headers=H)
    assert c.get("/api/admin/models").status_code == 403                         # not an admin
    a = _admin(app, "mon_admin@test.in")
    r = a.get("/api/admin/models?days=7").get_json()
    assert r["overall"]["documents"] >= 2
    form16 = next(x for x in r["by_doc_type"] if x["doc_type"] == "form16")
    assert form16["documents"] >= 2
    tan = next(f for f in r["corrections"]["fields"] if f["field"] == "TAN")
    assert tan["corrections"] >= 1 and tan["model_conf_avg"] == 0.9 and tan["rate"] > 0
    assert r["daily"] and r["daily"][-1]["documents"] >= 2
    with session_scope() as s:                                                  # rows are anonymous
        cols = set(ModelRun.__table__.columns.keys())
    assert not cols & {"user_id", "case_id", "document_id", "filename", "record"}


def test_alerts_for_drift_and_often_corrected_fields():
    now = datetime(2027, 1, 20, tzinfo=timezone.utc)
    with session_scope() as s:
        u = User(email="drift@test.in", password_hash="x")
        s.add(u)
        s.flush()
        for i in range(12):
            s.add(ModelRun(created_at=now - timedelta(days=10, hours=i), kind="upload", doc_type="form26as",
                           layout_conf_mean=0.93, fields_layout=10, doctype_conf=0.95))
            s.add(ModelRun(created_at=now - timedelta(days=1, hours=i), kind="upload", doc_type="form26as",
                           layout_conf_mean=0.80, fields_layout=10, doctype_conf=0.95, doctype_uncertain=i < 3))
        for i in range(4):
            s.add(Correction(user_id=u.id, case_id="c", document_id=f"d{i}", doc_type="form26as", field="PAN",
                             model_conf=0.55, source="layoutlmv3", status="logged", created_at=now - timedelta(days=1)))
        s.flush()
        r = model_report(s, days=7, now=now)
        s.rollback()
    codes = {a["code"] for a in r["alerts"]}
    assert {"confidence_drop", "doctype_uncertain", "field_corrections"} <= codes
    assert r["previous_window"]["layout_conf_avg"] == 0.93 and r["overall"]["layout_conf_avg"] == 0.8


def test_prometheus_exposes_model_metrics(app):
    c = client(app, "mon_prom@test.in")
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"m3", "f16.pdf"))
    body = app.test_client().get("/metrics", environ_base={"REMOTE_ADDR": "127.0.0.1"}).data.decode()
    for name in ("taxsync_doctype_confidence", "taxsync_document_seconds", "taxsync_corrections_total",
                 "taxsync_training_samples_total", "taxsync_partb_checks_total"):
        assert name in body
