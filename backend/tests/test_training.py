"""Corrections -> training samples: word alignment, labels, consent, withdrawal, export (real OCR, no models)."""
import json
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from taxsync.training.samples import build_sample, find_value, label_page, spacy_example

from test_api import H, app, client, upload  # noqa: F401  (app is the fixture)

BACKEND = Path(__file__).resolve().parents[1]


def W(text, x, line, y=100):
    return {"text": text, "box": [x, y + 40 * line, x + 12 * len(text), y + 40 * line + 20], "line": (0, 0, line), "conf": 95}


def test_find_value_by_amount_date_and_close_text():
    words = [W("Gross", 10, 0), W("salary", 80, 0), W("1,50,000.00", 200, 0),
             W("Employee", 10, 1), W("PAN", 120, 1), W("ABCPE1Z34F", 200, 1),
             W("Period", 10, 2), W("01-Apr-2025", 200, 2)]
    from decimal import Decimal
    from datetime import date
    assert find_value(words, "AMOUNT_PAID", Decimal("150000"), "150000")[:2] == (2, 3)       # amounts compared as amounts
    assert find_value(words, "PERIOD_FROM", date(2025, 4, 1), "01/04/2025")[:2] == (7, 8)      # dates compared as dates
    s, e, sim = find_value(words, "EMPLOYEE_PAN", "ABCPE1234F", "ABCPE1234F")                  # OCR misread 2 -> Z
    assert (s, e) == (5, 6) and 0.8 <= sim < 1
    assert find_value(words, "EMPLOYEE_PAN", "QQQQQ9999Q", "QQQQQ9999Q") is None


def test_labels_keep_other_fields_and_move_the_corrected_one():
    words = [W("Employer", 10, 0), W("ACME", 120, 0), W("LTD", 180, 0), W("PAN", 10, 1), W("AAAAA1111A", 80, 1),
             W("Employee", 10, 2), W("PAN", 120, 2), W("ABCPE1234F", 200, 2)]
    box = lambda a, b: [words[a]["box"][0], words[a]["box"][1], words[b]["box"][2], words[b]["box"][3]]  # noqa: E731
    spans = [{"field": "EMPLOYER_NAME", "text": "ACME LTD", "box": box(1, 2)},
             {"field": "EMPLOYEE_PAN", "text": "AAAAA1111A", "box": box(4, 4)}]          # the model took the wrong PAN
    tags = label_page(words, spans, "EMPLOYEE_PAN", 7, 8)
    assert tags == ["O", "B-EMPLOYER_NAME", "I-EMPLOYER_NAME", "O", "O", "O", "O", "B-EMPLOYEE_PAN"]
    sp = spacy_example(words, tags)
    assert [sp["text"][a:b] + "|" + lab for a, b, lab in sp["entities"]] == ["ACME LTD|EMPLOYER_NAME", "ABCPE1234F|EMPLOYEE_PAN"]


def _pdf(lines):
    doc = pymupdf.open()
    page = doc.new_page()
    for i, t in enumerate(lines):
        page.insert_text((60, 90 + 28 * i), t, fontsize=13)
    return doc.tobytes()


PAGE = ["FORM NO. 16", "Name of the Employer: ACME SOFTWARE LTD", "PAN of the Deductor: AAACA1111B",
        "PAN of the Employee: ABCPE1234X", "Gross salary: 12,40,000.00"]


def test_build_sample_from_a_real_page():
    from taxsync.ocr.engine import ocr_image
    from taxsync.ocr.pdf import load_pages
    pages = load_pages(_pdf(PAGE), "f16.pdf")
    rec = {"doc_type": "form16", "fields": {"EMPLOYEE_PAN": {"value": "ABCPE1234X", "raw": "abcpe1234x", "source": "user"}},
           "spans": [], "page_sizes": [[pages[0].shape[1], pages[0].shape[0]]]}
    status, sample = build_sample(pages, rec, "EMPLOYEE_PAN", ocr_image, "s1")
    assert status == "ready"
    i = sample["ner_tags"].index("B-EMPLOYEE_PAN")
    assert sample["words"][i] == "ABCPE1234X" and len(sample["words"]) == len(sample["bboxes"]) == len(sample["ner_tags"])
    assert all(0 <= v <= 1000 for b in sample["bboxes"] for v in b) and sample["image_jpeg"]
    a, b, lab = sample["spacy"]["entities"][0]
    assert sample["spacy"]["text"][a:b] == "ABCPE1234X" and lab == "EMPLOYEE_PAN"
    rec["fields"]["EMPLOYEE_PAN"].update(value="ZZZZZ0000Z", raw="ZZZZZ0000Z")
    assert build_sample(pages, rec, "EMPLOYEE_PAN", ocr_image)[0] == "unaligned"


def _case_with_page(c):
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    upload(c, cid, (_pdf(PAGE), "f16.pdf"))
    doc = c.get(f"/api/cases/{cid}").get_json()["documents"][0]
    return cid, doc["id"]


def _corrections(c):
    return {x["field"]: x for x in json.loads(c.get("/api/me/data").data)["training_samples"]}


def test_corrections_without_consent_are_logged_only(app):
    c = client(app, "nocons@test.in")
    cid, did = _case_with_page(c)
    c.put(f"/api/cases/{cid}/documents/{did}", json={"fields": {"EMPLOYEE_PAN": "ABCPE1234X"},
                                                     "form16": {"amount_paid": "1240000"}}, headers=H)
    rows = _corrections(c)
    assert rows["EMPLOYEE_PAN"]["status"] == "logged" and rows["EMPLOYEE_PAN"]["sample"] is None
    assert rows["EMPLOYEE_PAN"]["model_conf"] == 0.9 and rows["form16.amount_paid"]["status"] == "logged"
    c.put(f"/api/cases/{cid}/documents/{did}", json={"fields": {"TAN": "ABCD12345E"}}, headers=H)   # unchanged value
    assert "TAN" not in _corrections(c)


def test_corrections_with_consent_become_samples_and_withdrawal_deletes_them(app):
    c = client(app, "cons@test.in")
    c.put("/api/me/consents", json={"model_improvement": True}, headers=H)
    cid, did = _case_with_page(c)
    c.put(f"/api/cases/{cid}/documents/{did}", json={"fields": {"EMPLOYEE_PAN": "ABCPE1234X", "CERT_NO": "NOTONPAGE7"}}, headers=H)
    rows = _corrections(c)
    pan = rows["EMPLOYEE_PAN"]
    assert pan["status"] == "ready" and pan["sample"]["corrected"]["matched"] == "ABCPE1234X"
    assert pan["model_conf"] == 0.9 and rows["CERT_NO"]["status"] == "unaligned"
    # a second edit of the same field updates the same row and keeps what the MODEL had
    c.put(f"/api/cases/{cid}/documents/{did}", json={"fields": {"EMPLOYEE_PAN": "ABCPE1234Y"}}, headers=H)
    c.put(f"/api/cases/{cid}/documents/{did}", json={"fields": {"EMPLOYEE_PAN": "ABCPE1234X"}}, headers=H)
    rows = _corrections(c)
    assert rows["EMPLOYEE_PAN"]["status"] == "ready" and rows["EMPLOYEE_PAN"]["model_conf"] == 0.9
    c.put("/api/me/consents", json={"model_improvement": False}, headers=H)
    rows = _corrections(c)
    assert all(r["sample"] is None for r in rows.values()) and rows["EMPLOYEE_PAN"]["status"] == "withdrawn"
    r = c.delete("/api/auth/me", json={"password": "secret123"}, headers=H).get_json()["report"]
    assert r["training_samples"] == 0 and r["correction_records"] == 2


def test_export_script_writes_both_formats(app, tmp_path):
    c = client(app, "export@test.in")
    c.put("/api/me/consents", json={"model_improvement": True}, headers=H)
    cid, did = _case_with_page(c)
    c.put(f"/api/cases/{cid}/documents/{did}", json={"fields": {"EMPLOYEE_PAN": "ABCPE1234X"}}, headers=H)
    out = tmp_path / "td"
    r = subprocess.run([sys.executable, "scripts/export_training_data.py", "--out", str(out), "--mask"],
                       cwd=BACKEND, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    lm = [json.loads(x) for x in (out / "layoutlmv3" / "train.jsonl").read_text(encoding="utf-8").splitlines()]
    mine = [x for x in lm if "B-EMPLOYEE_PAN" in x["ner_tags"]]
    assert mine and (out / "layoutlmv3" / mine[0]["image"]).exists()
    w = mine[0]["words"][mine[0]["ner_tags"].index("B-EMPLOYEE_PAN")]
    assert w != "ABCPE1234X" and len(w) == 10 and w[:5].isalpha() and w[5:9].isdigit()       # masked, same shape
    sp = [json.loads(x) for x in (out / "spacy" / "train.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(e[2] == "EMPLOYEE_PAN" for x in sp for e in x["entities"])
    assert "EMPLOYEE_PAN" in json.loads((out / "manifest.json").read_text())["fields"]


def test_retraining_scripts_run_end_to_end(app, tmp_path):
    """tiny random models stand in for the real ones: checks encoding, training loop, scoring and saving"""
    from tiny_models import make_layoutlm, make_spacy
    c = client(app, "retrain@test.in")
    c.put("/api/me/consents", json={"model_improvement": True}, headers=H)
    cid, did = _case_with_page(c)
    c.put(f"/api/cases/{cid}/documents/{did}", json={"fields": {"EMPLOYEE_PAN": "ABCPE1234X"}}, headers=H)
    data = tmp_path / "td"
    subprocess.run([sys.executable, "scripts/export_training_data.py", "--out", str(data)], cwd=BACKEND, check=True,
                   capture_output=True)
    sp = make_spacy(tmp_path / "sp")
    r = subprocess.run([sys.executable, "scripts/retrain_spacy.py", "--data", str(data), "--model", str(sp),
                        "--out", str(tmp_path / "sp2"), "--epochs", "2", "--force"], cwd=BACKEND, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (tmp_path / "sp2" / "meta.json").exists() and "after" in json.loads((tmp_path / "sp2" / "retrain_report.json").read_text())
    lm = make_layoutlm(tmp_path / "lm")
    r = subprocess.run([sys.executable, "scripts/retrain_layoutlm.py", "--data", str(data), "--model", str(lm),
                        "--out", str(tmp_path / "lm2"), "--epochs", "1", "--force"], cwd=BACKEND, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    rep = json.loads((tmp_path / "lm2" / "retrain_report.json").read_text())
    assert (tmp_path / "lm2" / "model.safetensors").exists() and rep["after"]["corrected_field_found"] is not None
