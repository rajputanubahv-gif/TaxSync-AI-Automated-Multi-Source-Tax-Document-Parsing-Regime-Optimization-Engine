"""Validated document records + user inputs -> india-tax-guru -> Old vs New regime (AY 2026-27).

Where every number comes from (shown to the user in "inputs_used"):
  salary            Form 16 Part A 'amount paid/credited' per employer (duplicates by TAN + certificate removed);
                    if there is no Form 16, 26AS section-192 amounts per deductor
  salary TDS        26AS section 192 if a 26AS was uploaded (that is what the department credits), else Form 16
  other TDS         26AS rows of every other section
  interest          26AS section 194A amounts (FD / deposit interest) + bank statement savings interest
  dividend          26AS section 194 amounts
  other income      26AS 194H / 194J / others -> 'other sources' (user should confirm on the Review page)
  deductions        typed in by the user (Form 16 Part A has no deductions)
Requirement: india-tax-guru==0.2.1
"""
from decimal import ROUND_HALF_UP, Decimal

from india_tax_guru.models import (AgeBand, Deductions, OtherIncome, SalaryComponent, SalaryIncome,
                                   TaxesPaid, TaxpayerProfile)
from india_tax_guru.regime import compare_regimes
from india_tax_guru.rules.ay2026_27 import RULES

from config import ASSESSMENT_YEAR
from taxsync.tax.deductions import resolved_inputs
from taxsync.tax.explain import explain

ENGINE = "india-tax-guru 0.2.1"
D0 = Decimal(0)


def rupees(x) -> int:
    return int(Decimal(str(x or 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _v(rec, field):
    return ((rec.get("fields") or {}).get(field) or {}).get("value")


def gather_inputs(records, user=None):
    """records (from taxsync.extraction.fields.build_record) -> plain numbers + where they came from"""
    user = user or {}
    f16 = [r for r in records if r["doc_type"] == "form16"]
    a26 = [r for r in records if r["doc_type"] == "form26as"]
    bank = [r for r in records if r["doc_type"] == "bank_statement"]
    notes, used = [], []

    # ---- salary per employer
    employers, seen = [], set()
    for r in f16:
        key = (_v(r, "TAN"), _v(r, "CERT_NO"))
        if key in seen:
            notes.append(f"duplicate Form 16 ignored (TAN {key[0]}, certificate {key[1]})")
            continue
        seen.add(key)
        paid = (r.get("form16") or {}).get("amount_paid")
        if paid is None:
            notes.append(f"Form 16 of {_v(r, 'EMPLOYER_NAME')}: amount paid missing - not counted")
            continue
        pb = (r.get("part_b") or {}).get("items", {})
        exempt = pb.get("exempt_total") if pb.get("exempt_total", {}).get("verified") else None
        employers.append({"name": _v(r, "EMPLOYER_NAME") or "Employer", "tan": key[0], "salary": paid,
                          "tds": (r.get("form16") or {}).get("tds_deducted") or D0, "source": r["form16"].get("paid_source", "Form 16"),
                          "exempt_10": exempt["value"] if exempt else D0})

    # HRA worked out with the HRA calculator (rent not given to the employer) replaces the Part B figure
    hra_user = (user or {}).get("hra_exempt")
    if employers and hra_user not in (None, ""):
        value = D0 if str(hra_user).lower() == "none" else Decimal(str(hra_user))
        if value > 0 or str(hra_user).lower() == "none":
            for i, e in enumerate(employers):
                e["exempt_10"] = value if i == 0 else D0
                e["exempt_source"] = "HRA calculator (entered by you)"

    rows = [(d, row) for x in a26 for d in x["form26as"]["deductors"] for row in d["rows"]]
    sec = lambda row: (row["section"] or "").upper()
    if not employers:
        by_tan = {}
        for d, row in rows:
            if sec(row).startswith("192"):
                e = by_tan.setdefault(d["tan"] or d["name"], {"name": d["name"] or "Employer", "tan": d["tan"],
                                                             "salary": D0, "tds": D0, "source": "26AS sec 192"})
                e["salary"] += row["amount_paid"] or D0
                e["tds"] += row["tds_deducted"] or D0
        employers = list(by_tan.values())
        if employers:
            notes.append("no Form 16 uploaded - salary taken from 26AS section 192 entries")

    # ---- TDS
    tds_192_26 = sum((row["tds_deducted"] or D0 for _, row in rows if sec(row).startswith("192")), D0)
    tds_salary = tds_192_26 if a26 else sum((e["tds"] for e in employers), D0)
    tds_other = sum((row["tds_deducted"] or D0 for _, row in rows if not sec(row).startswith("192")), D0)

    # ---- other income
    fd_interest = sum((row["amount_paid"] or D0 for _, row in rows if sec(row).startswith("194A")), D0)
    dividend = sum((row["amount_paid"] or D0 for _, row in rows if sec(row) == "194"), D0)
    other_src = sum((row["amount_paid"] or D0 for _, row in rows
                     if sec(row) and not sec(row).startswith(("192", "194A")) and sec(row) != "194"), D0)
    sb_interest = sum((b["bank_statement"]["savings_interest"] for b in bank), D0)
    if other_src:
        notes.append("26AS has non-salary, non-interest receipts (e.g. 194H/194J) - added to 'other sources'; "
                      "confirm on the Review page")

    for e in employers:
        used.append({"item": f"Salary - {e['name']}", "amount": e["salary"], "source": e["source"]})
        if e.get("exempt_10"):
            used.append({"item": "Exempt allowances u/s 10 (HRA/LTA, old regime only)", "amount": e["exempt_10"],
                         "source": e.get("exempt_source", "Form 16 Part B (verified)")})
    used += [
        {"item": "TDS on salary", "amount": tds_salary, "source": "26AS sec 192" if a26 else "Form 16"},
        {"item": "Other TDS", "amount": tds_other, "source": "26AS (non-192)"},
        {"item": "FD / deposit interest", "amount": fd_interest, "source": "26AS sec 194A"},
        {"item": "Savings bank interest", "amount": sb_interest, "source": "bank statement"},
        {"item": "Dividend", "amount": dividend, "source": "26AS sec 194"},
        {"item": "Other sources", "amount": other_src, "source": "26AS other sections"},
    ]
    _, ded_used, _ = resolved_inputs(records, user)
    for k, v in ded_used.items():
        if v["value"]:
            used.append({"item": v["label"], "amount": v["value"],
                         "source": {"user": "entered by user", "verified": "Form 16 Part B (verified)",
                                    "auto": v["source"]}.get(v["status"], v["source"])})

    return {"employers": employers, "tds_salary": tds_salary, "tds_other": tds_other, "fd_interest": fd_interest,
            "sb_interest": sb_interest, "dividend": dividend, "other_sources": other_src,
            "inputs_used": used, "notes": notes}


# the app's age bands (what the user picks) -> the tax library's names
AGE_BANDS = {"below_60": AgeBand.BELOW_60, "60_to_80": AgeBand.SENIOR_60_80, "above_80": AgeBand.SUPER_SENIOR_80_PLUS}


def age_band(value):
    if value in AGE_BANDS:
        return AGE_BANDS[value]
    try:
        return AgeBand(value or "below_60")
    except ValueError:
        return AgeBand.BELOW_60


def build_profile(inp, user=None):
    user = user or {}
    salaries = [SalaryIncome(employer_name=e["name"],
                             components=[SalaryComponent("Gross salary (Form 16)", rupees(e["salary"]))] + (
                                 [SalaryComponent("Exempt allowances u/s 10 (Form 16 Part B)", 0,
                                                  section_10_14_exempt_amount=rupees(e["exempt_10"]))]
                                 if e.get("exempt_10") else []),
                             professional_tax_paid=rupees(user.get("professional_tax")) if i == 0 else 0)
                for i, e in enumerate(inp["employers"])]
    return TaxpayerProfile(
        assessment_year=ASSESSMENT_YEAR,
        age_band=age_band(user.get("age_band")),
        salaries=salaries,
        other_income=OtherIncome(savings_bank_interest=rupees(inp["sb_interest"]), fd_interest=rupees(inp["fd_interest"]),
                                 dividend_income=rupees(inp["dividend"]), other_sources=rupees(inp["other_sources"])),
        deductions=Deductions(section_80c=rupees(user.get("80c")), section_80d_self_family=rupees(user.get("80d")),
                              section_80d_parents=rupees(user.get("80d_parents")),
                              parents_are_senior_citizens=bool(user.get("parents_senior")),
                              section_80ccd_1b=rupees(user.get("80ccd_1b")),
                              section_80tta_or_ttb=rupees(user.get("80tta")),
                              section_80e_education_loan_interest=rupees(user.get("80e")),
                              section_80g_deductible=rupees(user.get("80g"))),
        taxes_paid=TaxesPaid(tds_salary=rupees(inp["tds_salary"]), tds_other=rupees(inp["tds_other"])),
    )


def _side(r):
    return {"gross_total_income": r.gross_total_income, "deductions": r.deductions_claimed,
            "taxable_income": r.total_income, "slab_tax": r.tax_on_slab_income, "rebate_87a": r.rebate_87a,
            "surcharge": r.surcharge, "cess": r.cess, "total_tax": r.total_tax_liability,
            "tds_paid": r.taxes_already_paid, "refund": r.refund_due, "payable": r.balance_payable,
            "notes": list(r.notes)}


def compute_tax(records, user=None):
    resolved, _, _ = resolved_inputs(records, user)      # user > verified Part B > auto (80TTA)
    inp = gather_inputs(records, user)                    # labels each number with where it came from
    if not inp["employers"] and not any(inp[k] for k in ("fd_interest", "sb_interest", "dividend", "other_sources")):
        return {"engine": ENGINE, "assessment_year": ASSESSMENT_YEAR, "error": "no income found in the documents",
                "inputs_used": inp["inputs_used"], "notes": inp["notes"]}
    c = compare_regimes(build_profile(inp, resolved), RULES)
    out = {"engine": ENGINE, "assessment_year": ASSESSMENT_YEAR,
           "old": _side(c.old), "new": _side(c.new), "recommended": c.recommended, "savings": c.savings,
           "inputs_used": inp["inputs_used"], "notes": inp["notes"]}
    out["explain"] = explain(out, inp, resolved)          # "Why this result?" on the Compare page
    return out
