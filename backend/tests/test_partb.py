"""pytest: Form 16 Part B reader, deduction suggestions, and their use in the tax.  python -m pytest tests -q"""
import json
import sys
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from taxsync.extraction.part_b import deductions_from_part_b, read_part_b   # noqa: E402
from taxsync.ocr.engine import _reading_order                              # noqa: E402
from taxsync.ocr.pdf import pdf_text_words                                 # noqa: E402
from taxsync.tax.deductions import suggest_deductions                     # noqa: E402
from taxsync.tax.itg_adapter import compute_tax                           # noqa: E402

S = Path(__file__).resolve().parent / "samples"


def _part_b():
    words = pdf_text_words((S / "sample_form16_part_b.pdf").read_bytes())[0]
    return read_part_b(_reading_order([dict(w) for w in words]), 1654)


def test_part_b_text_layer_all_checks_agree():
    pb = _part_b()
    t = json.loads((S / "sample_form16_part_b_truth.json").read_text())
    assert pb["verified"] and pb["regime_opted"] == "old"
    assert pb["items"]["gross_total"]["value"] == D(t["gross"])
    assert pb["items"]["taxable_income"]["value"] == D(t["taxable"])
    d = deductions_from_part_b(pb)
    assert d["80c"]["value"] == D(150000) and d["80c"]["verified"]
    assert d["80d"]["value"] == D(25000) and d["80ccd_1b"]["value"] == D(50000)
    assert d["professional_tax"]["value"] == D(2500)


def f16(paid, tds, part_b=None):
    r = {"doc_type": "form16", "fields": {"TAN": {"value": "ABCD12345E"}, "CERT_NO": {"value": "C1"},
                                         "EMPLOYER_NAME": {"value": "ACME"}},
         "form16": {"amount_paid": D(paid), "tds_deducted": D(tds)}}
    if part_b:
        r["part_b"] = part_b
    return r


def bank(txns, interest=D(0)):
    return {"doc_type": "bank_statement", "fields": {},
            "bank_statement": {"transactions": txns, "savings_interest": interest}}


def test_suggestions_from_bank_and_prompt_for_part_b():
    b = bank([{"description": "ECS LIC OF INDIA PREMIUM 123", "amount": D(24000), "kind": "debit"},
              {"description": "STAR HEALTH INSURANCE RENEWAL", "amount": D(18500), "kind": "debit"},
              {"description": "UPI/1234/PUBLIC TRANSPORT", "amount": D(300), "kind": "debit"},   # 'PUBLIC' is not LIC
              {"description": "BY CREDIT INTEREST-INT.PD", "amount": D(640), "kind": "credit"}], D(640))
    s = suggest_deductions([f16(1500000, 0), b])
    v = s["values"]
    assert v["80c"]["value"] == D(24000) and v["80c"]["status"] == "suggested"
    assert v["80d"]["value"] == D(18500) and v["80d"]["status"] == "suggested"
    assert v["80tta"]["value"] == D(640) and v["80tta"]["status"] == "auto"
    assert any("Part B" in p for p in s["prompts"])


def test_verified_part_b_used_without_typing_but_suggestions_are_not():
    pb = _part_b()
    r = compute_tax([f16(1089980, 0, pb)])                       # no user inputs at all
    items = {i["item"]: i for i in r["inputs_used"]}
    assert any("80C" in k and v["source"].startswith("Form 16 Part B") for k, v in items.items())
    assert any(k.startswith("Exempt allowances") for k in items)  # HRA from Part B, old regime only
    assert r["old"]["deductions"] >= 225000
    # bank suggestion alone must NOT change the tax until the user confirms it
    b = bank([{"description": "LIC PREMIUM", "amount": D(50000), "kind": "debit"}])
    assert compute_tax([f16(1500000, 0), b])["old"]["deductions"] == 0
    assert compute_tax([f16(1500000, 0), b], {"80c": 50000})["old"]["deductions"] == 50000


def test_zero_inputs_do_not_wipe_part_b():
    """a form/CLI sends 0 for empty boxes - that must not replace verified Part B values"""
    pb = _part_b()
    zeros = {"80c": 0, "80d": 0.0, "80ccd_1b": "", "professional_tax": 0}
    assert compute_tax([f16(1089980, 0, pb)], zeros)["old"]["deductions"] == \
        compute_tax([f16(1089980, 0, pb)], {})["old"]["deductions"]
    assert compute_tax([f16(1089980, 0, pb)], {"80c": "none"})["old"]["deductions"] == \
        compute_tax([f16(1089980, 0, pb)], {})["old"]["deductions"] - 150000


def test_part_b_survives_json_round_trip():
    import json as _json
    from taxsync.serialize import from_jsonable, to_jsonable
    rec = f16(1089980, 0, _part_b())
    back = from_jsonable(_json.loads(_json.dumps(to_jsonable(rec))))
    assert compute_tax([back])["old"]["deductions"] == compute_tax([rec])["old"]["deductions"]
    assert suggest_deductions([back])["values"]["80c"]["status"] == "verified"


def _raw_items():
    """raw (unchecked) items of the sample Part B, as one reading would give them"""
    from taxsync.extraction.part_b import _collect
    words = pdf_text_words((S / "sample_form16_part_b.pdf").read_bytes())[0]
    return _collect(_reading_order([dict(w) for w in words]), 1654)


def test_scan_readings_are_combined():
    """each OCR reading of a scan loses a different row; together they verify every deduction"""
    import copy
    from taxsync.extraction.part_b import _finish, _merge
    items, regime = _raw_items()
    a, b = copy.deepcopy(items), copy.deepcopy(items)
    del a["via_total"], a["taxable_income"]                 # reading 1 lost the Chapter VI-A total rows
    del b["d80d"], b["gti"]                                 # reading 2 lost other rows
    alone = [_finish(copy.deepcopy(x), regime) for x in (a, b)]
    assert not any(deductions_from_part_b(pb)["80c"]["verified"] and pb["verified"] for pb in alone[:1])
    pb = _finish(*_merge([(a, regime), (b, regime)]))
    assert pb["verified"]
    d = deductions_from_part_b({**pb, "read_from": "ocr"})
    assert d["80c"]["verified"] and d["80d"]["verified"] and d["80d"]["value"] == D(25000)


def test_scan_specks_and_zero_salary_are_not_trusted():
    import copy
    from taxsync.extraction.part_b import _finish
    items, regime = _raw_items()
    bad = copy.deepcopy(items)
    for k in ("salary_income", "gti"):                      # a broken reading where income came out as 0
        bad[k]["value"], bad[k]["candidates"] = D(0), [D(0)]
    pb = _finish(bad, regime)
    assert not pb["verified"] and not any(i["verified"] for i in pb["items"].values())
