"""Checks ACROSS documents of one user (Form 16 vs 26AS vs bank statement)."""
import difflib
from decimal import Decimal

from config import ASSESSMENT_YEAR

TOL = Decimal("1.00")


def _val(rec, field):
    return ((rec.get("fields") or {}).get(field) or {}).get("value")


def _similar(a, b):
    a, b = " ".join(str(a).upper().split()), " ".join(str(b).upper().split())
    return difflib.SequenceMatcher(None, a, b).ratio()


def cross_check(records, target_ay=ASSESSMENT_YEAR):
    issues = []
    add = lambda level, check, msg: issues.append({"level": level, "check": check, "message": msg})
    f16 = [r for r in records if r["doc_type"] == "form16"]
    a26 = [r for r in records if r["doc_type"] == "form26as"]
    bank = [r for r in records if r["doc_type"] == "bank_statement"]

    # ---- assessment year
    for r in f16 + a26:
        ay = _val(r, "ASSESSMENT_YEAR")
        if ay and ay != target_ay:
            add("warning", "assessment_year", f"{r['doc_type']} is for AY {ay}, but the calculation is for AY {target_ay}")

    # ---- same person
    pans = {("form16", _val(r, "EMPLOYEE_PAN")) for r in f16} | {("form26as", _val(r, "PAN")) for r in a26}
    distinct = {p for _, p in pans if p}
    if len(distinct) > 1:
        add("error", "pan", f"documents belong to different PANs: {sorted(distinct)}")
    names = [(r["doc_type"], _val(r, k)) for r in records
             for k in ("EMPLOYEE_NAME", "ASSESSEE_NAME", "ACCOUNT_NAME") if _val(r, k)]
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            if _similar(names[i][1], names[j][1]) < 0.8:
                add("warning", "name", f"name differs: {names[i][0]} '{names[i][1]}' vs {names[j][0]} '{names[j][1]}'")

    # ---- Form 16 TDS must show up in 26AS (same TAN, section 192)
    for r in f16:
        tan, tds = _val(r, "TAN"), (r.get("form16") or {}).get("tds_deducted")
        if not a26 or not tan or tds is None:
            continue
        matches = [d for x in a26 for d in x["form26as"]["deductors"] if d["tan"] == tan]
        if not matches:
            add("warning", "tds_26as", f"employer TAN {tan} (Form 16 TDS {tds}) not found in Form 26AS")
            continue
        tds_26 = sum((row["tds_deducted"] or Decimal(0) for d in matches for row in d["rows"]
                      if (row["section"] or "192").startswith("192")), Decimal(0))
        if abs(tds_26 - tds) > TOL:
            add("warning", "tds_26as", f"TAN {tan}: Form 16 TDS {tds} vs 26AS TDS {tds_26} (difference {tds - tds_26})")
        else:
            add("info", "tds_26as", f"TAN {tan}: Form 16 TDS matches 26AS ({tds})")

    # ---- interest: 26AS 194A vs bank savings interest
    int_26 = sum((x["form26as"]["interest_income"] for x in a26), Decimal(0))
    int_bank = sum((b["bank_statement"]["savings_interest"] for b in bank), Decimal(0))
    if int_bank and not int_26:
        add("info", "interest", f"bank statement shows savings interest {int_bank} (taxable under 'other sources')")
    if int_26 and int_bank and abs(int_26 - int_bank) > TOL:
        add("info", "interest", f"interest in 26AS (194A) {int_26} vs bank statement {int_bank}")
    return issues
