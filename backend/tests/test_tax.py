"""pytest: tax numbers checked by hand for AY 2026-27 (FY 2025-26). Run from backend/:  python -m pytest tests -q"""
import sys
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from taxsync.tax.itg_adapter import compute_tax  # noqa: E402


def f16(paid, tds, tan="ABCD12345E", cert="CERT001"):
    return {"doc_type": "form16", "fields": {"TAN": {"value": tan}, "CERT_NO": {"value": cert},
                                             "EMPLOYER_NAME": {"value": "ACME LTD"}},
            "form16": {"amount_paid": D(paid), "tds_deducted": D(tds)}}


def a26(rows):
    return {"doc_type": "form26as", "fields": {},
            "form26as": {"deductors": [{"name": "X", "tan": "ABCD12345E", "rows": [
                {"section": s, "amount_paid": D(p), "tds_deducted": D(t)} for s, p, t in rows]}]}}


def test_12_75_lakh_new_regime_zero():
    r = compute_tax([f16(1275000, 0)])
    assert r["new"]["total_tax"] == 0                 # 75k standard deduction + 87A rebate up to 12L
    assert r["old"]["total_tax"] == 187200


def test_15_lakh():
    r = compute_tax([f16(1500000, 90000)])
    assert r["new"]["total_tax"] == 97500
    assert r["old"]["total_tax"] == 257400
    assert r["recommended"] == "new"
    assert r["new"]["payable"] == 7500


def test_marginal_relief_87a():
    assert compute_tax([f16(1285000, 0)])["new"]["total_tax"] == 10400   # relief caps tax at income over 12L, + cess


def test_old_regime_with_deductions():
    r = compute_tax([f16(1000000, 0)], {"80c": 150000, "80d": 25000})
    assert r["old"]["total_tax"] == 70200


def test_26as_tds_and_interest_are_used():
    r = compute_tax([f16(1500000, 90000), a26([("192", 1500000, 90000), ("194A", 40000, 4000)])],
                    {"80c": 150000, "80d": 25000})
    assert r["new"]["total_tax"] == 103740           # 14.65L taxable
    assert r["old"]["total_tax"] == 215280           # 13.15L taxable
    assert r["new"]["tds_paid"] == 94000


def test_duplicate_form16_counted_once():
    r = compute_tax([f16(1500000, 90000), f16(1500000, 90000)])
    assert r["new"]["total_tax"] == 97500
    assert any("duplicate" in n for n in r["notes"])


def test_salary_from_26as_when_no_form16():
    r = compute_tax([a26([("192", 750000, 0), ("192", 750000, 0)])])
    assert r["new"]["total_tax"] == 97500


def test_senior_age_bands_reach_the_tax_engine():
    """the app's '60_to_80' / 'above_80' must map to the library's own names (it used to crash with a 500)"""
    from taxsync.tax.itg_adapter import age_band
    from india_tax_guru.models import AgeBand
    assert age_band("60_to_80") is AgeBand.SENIOR_60_80 and age_band("above_80") is AgeBand.SUPER_SENIOR_80_PLUS
    assert age_band(None) is AgeBand.BELOW_60 and age_band("below_60") is AgeBand.BELOW_60
