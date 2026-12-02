"""ITR-1 (Sahaj) pre-filled draft for AY 2026-27, in the JSON layout of the department's ITR-1 utility.

What it does
  * fills what the documents prove: name and PAN, salary per employer, exempt allowances (old regime),
    standard deduction, professional tax, interest / dividend income, Chapter VI-A deductions, the tax
    computation of the chosen regime, TDS per employer (Form 16 / 26AS 192) and per other deductor (26AS),
    refund or balance payable
  * checks ITR-1 eligibility (total income up to 50 lakh, no business / professional receipts, etc.)
  * leaves out what no document contains - address, date of birth, Aadhaar, mobile, bank account for the
    refund, verification - and lists them in "to_complete"

The file is a DRAFT for the official offline utility (Import -> pre-filled JSON), never for direct upload:
the user must open it there, complete the missing parts and check every value.

Validation: the element names follow the department's ITR-1 schema as published for recent years. If the
official schema of AY 2026-27 is saved in taxsync/itr/schema/ (download it from incometax.gov.in -> Downloads
-> Income Tax Returns -> ITR-1 -> Schema), the draft is validated against it and every difference is listed.
"""
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from india_tax_guru.regime import compare_regimes
from india_tax_guru.rules.ay2026_27 import RULES

from taxsync.tax.deductions import resolved_inputs
from taxsync.tax.itg_adapter import build_profile, gather_inputs, rupees

SCHEMA_DIR = Path(__file__).resolve().parent / "schema"
ITR1_LIMIT = 5_000_000
STD_DEDUCTION = {"old": 50_000, "new": 75_000}
CHAP_VIA = [("80c", "Section80C"), ("80ccd_1b", "Section80CCD1B"), ("80d", "Section80D"),
            ("80e", "Section80E"), ("80g", "Section80G")]
TO_COMPLETE = [                                          # (code, text) - the app shows its own translation
    ("personal", "Address, date of birth, Aadhaar, mobile number and email (PersonalInfo)"),
    ("bank", "Bank account(s) with IFSC - the refund is paid only to a pre-validated account (Refund)"),
    ("employer_category", "Nature of employment (EmployerCategory)"),
    ("verification", "Verification: name, father's name, place (Verification)"),
    ("interest", "Interest u/s 234A/B/C if any tax is still payable (the utility calculates it)"),
]


def _v(rec, field):
    return ((rec.get("fields") or {}).get(field) or {}).get("value")


def _name(records):
    for r in records:
        for f in ("EMPLOYEE_NAME", "ASSESSEE_NAME", "ACCOUNT_NAME"):
            v = _v(r, f)
            if v:
                parts = str(v).split()
                return {"FirstName": " ".join(parts[:-1]) or None, "SurNameOrOrgName": parts[-1]}
    return None


def _pan(records):
    for r in records:
        for f in ("EMPLOYEE_PAN", "PAN"):
            v = _v(r, f)
            if v:
                return str(v)
    return None


def build_itr1(records, user_inputs=None, regime=None):
    """-> {"itr": the JSON draft, "check": eligibility, totals and what is missing}"""
    user, _, _ = resolved_inputs(records, user_inputs)
    inp = gather_inputs(records, user_inputs)
    if not inp["employers"] and not any(inp[k] for k in ("fd_interest", "sb_interest", "dividend", "other_sources")):
        return {"error": "no income found in the documents"}
    cmp = compare_regimes(build_profile(inp, user), RULES)
    regime = regime or cmp.recommended
    side = cmp.old if regime == "old" else cmp.new
    old = regime == "old"

    # ---- salary (section 17 / 16)
    gross = sum(rupees(e["salary"]) for e in inp["employers"])
    exempt = sum(rupees(e.get("exempt_10")) for e in inp["employers"]) if old else 0
    net = max(0, gross - exempt)
    std = min(STD_DEDUCTION[regime], net)
    ptax = min(rupees(user.get("professional_tax")), 2500) if old and gross else 0
    inc_sal = max(0, net - std - ptax)

    # ---- other sources
    others = [("SAV", "Interest from Saving Account", inp["sb_interest"]),
              ("IFD", "Interest from Deposit(Bank/Post Office/Cooperative Society)", inp["fd_interest"]),
              ("DIV", "Dividend", inp["dividend"]), ("OTH", "Any Other", inp["other_sources"])]
    others = [(c, d, rupees(a)) for c, d, a in others if rupees(a)]
    inc_oth = sum(a for _, _, a in others)
    gti = inc_sal + inc_oth

    # ---- Chapter VI-A (old regime only; 80TTA up to 10,000 / 80TTB up to 50,000 for seniors)
    ded = {tag: (rupees(user.get(k)) if old else 0) for k, tag in CHAP_VIA}
    senior = (user_inputs or {}).get("age_band") in ("60_to_80", "above_80")
    tt = rupees(user.get("80tta")) if old else 0
    ded["Section80TTB" if senior else "Section80TTA"] = tt
    chap = rupees(side.deductions_claimed)
    capped = sum(ded.values()) != chap                    # the engine applied a limit (80C 1.5 lakh, 80D, 80TTA)
    ded["TotalChapVIADeductions"] = chap

    taxable = rupees(side.total_income)
    slab, rebate, cess = rupees(side.tax_on_slab_income), rupees(side.rebate_87a), rupees(side.cess)
    total_tax = rupees(side.total_tax_liability)
    tds_sal, tds_oth = rupees(inp["tds_salary"]), rupees(inp["tds_other"])

    # ---- TDS schedules
    tds_salaries = [{"EmployerOrDeductorOrCollectDetl": {"TAN": e.get("tan") or "", "EmployerOrDeductorOrCollecterName": e["name"]},
                     "IncChrgSal": rupees(e["salary"]), "TotalTDSSal": rupees(e["tds"])} for e in inp["employers"]]
    other_rows = {}
    for r in records:
        if r["doc_type"] != "form26as":
            continue
        for d in r["form26as"]["deductors"]:
            for row in d["rows"]:
                if (row["section"] or "").upper().startswith("192"):
                    continue
                k = d["tan"] or d["name"]
                x = other_rows.setdefault(k, {"tan": d["tan"] or "", "name": d["name"] or "", "amount": 0, "tds": 0})
                x["amount"] += rupees(row["amount_paid"])
                x["tds"] += rupees(row["tds_deducted"])
    tds_others = [{"EmployerOrDeductorOrCollectDetl": {"TAN": x["tan"], "EmployerOrDeductorOrCollecterName": x["name"]},
                   "AmtForTaxDeduct": x["amount"], "DeductedYr": "2025", "TotTDSOnAmtPaid": x["tds"],
                   "ClaimOutOfTotTDSOnAmtPaid": x["tds"]} for x in other_rows.values() if x["tds"]]

    itr1 = {
        "CreationInfo": {"SWVersionNo": "1.0", "SWCreatedBy": "TaxSync AI", "JSONCreatedBy": "TaxSync AI",
                         "JSONCreationDate": date.today().isoformat(), "IntermediaryCity": "Delhi", "Digest": "-"},
        "Form_ITR1": {"FormName": "ITR-1", "Description": "For Indls having Income from Salary, Pension, family "
                      "pension and Interest", "AssessmentYear": "2026", "SchemaVer": "Ver1.0", "FormVer": "Ver1.0"},
        "PersonalInfo": {k: v for k, v in {"AssesseeName": _name(records), "PAN": _pan(records)}.items() if v},
        "FilingStatus": {"ReturnFileSec": 11, "OptOutNewTaxRegime": "Y" if old else "N"},
        "ITR1_IncomeDeductions": {
            "GrossSalary": gross, "Salary": gross, "PerquisitesValue": 0, "ProfitsInSalary": 0,
            "AllwncExemptUs10": {"TotalAllwncExemptUs10": exempt}, "NetSalary": net,
            "DeductionUs16": std + ptax, "DeductionUs16ia": std, "EntertainmentAlw16ii": 0,
            "ProfessionalTaxUs16iii": ptax, "IncomeFromSal": inc_sal,
            "TotalIncomeOfHP": 0,
            "IncomeOthSrc": inc_oth,
            "OthersInc": {"OthersIncDtlsOthSrc": [{"OthSrcNatureDesc": c, "OthSrcOthNatOfInc": d, "OthSrcOthAmount": a}
                                                  for c, d, a in others]},
            "GrossTotIncome": gti,
            "UsrDeductUndChapVIA": dict(ded), "DeductUndChapVIA": dict(ded),
            "TotalIncome": taxable,
        },
        "ITR1_TaxComputation": {"TotalTaxPayable": slab, "Rebate87A": rebate, "TaxPayableOnRebate": max(0, slab - rebate),
                                "EducationCess": cess, "GrossTaxLiability": total_tax, "Section89": 0,
                                "NetTaxLiability": total_tax, "TotalIntrstPay": 0,
                                "IntrstPay": {"IntrstPayUs234A": 0, "IntrstPayUs234B": 0, "IntrstPayUs234C": 0,
                                              "LateFilingFee234F": 0},
                                "TotTaxPlusIntrstPay": total_tax},
        "TaxPaid": {"TaxesPaid": {"AdvanceTax": 0, "TDS": tds_sal + tds_oth, "TCS": 0, "SelfAssessmentTax": 0,
                                  "TotalTaxesPaid": tds_sal + tds_oth},
                    "BalTaxPayable": rupees(side.balance_payable)},
        "Refund": {"RefundDue": rupees(side.refund_due)},
        "TDSonSalaries": {"TDSonSalary": tds_salaries, "TotalTDSonSalaries": sum(x["TotalTDSSal"] for x in tds_salaries)},
        "TDSonOthThanSals": {"TDSonOthThanSal": tds_others,
                             "TotalTDSonOthThanSals": sum(x["ClaimOutOfTotTDSOnAmtPaid"] for x in tds_others)},
    }
    itr = {"ITR": {"ITR1": itr1}}

    # ---- eligibility + consistency
    reasons, warnings = [], []
    if taxable > ITR1_LIMIT:
        reasons.append({"code": "over_50_lakh", "message": "total income is above 50 lakh - use ITR-2"})
    if rupees(inp["other_sources"]):
        warnings.append({"code": "business_receipts", "message": "26AS shows receipts like commission / professional "
                         "fees (194H / 194J). If these are business or professional income, ITR-1 cannot be used "
                         "(ITR-3 or ITR-4)."})
    if len(inp["employers"]) > 1:
        warnings.append({"code": "several_employers",
                         "message": "more than one employer: check that the standard deduction is taken only once"})
    if gti != rupees(side.gross_total_income):
        warnings.append({"code": "gti_mismatch", "message": f"gross total income here ({gti}) differs from the tax "
                         f"engine ({rupees(side.gross_total_income)}) - check the salary and interest lines"})
    if rupees(side.balance_payable):
        warnings.append({"code": "payable", "message": "tax is still payable: pay it (challan 280, self-assessment tax) "
                         "before filing and add the challan in the utility; interest u/s 234A/B/C may apply"})
    if capped:
        warnings.append({"code": "capped", "message": "some deductions are above their limit: the total uses the "
                         "allowed amount - lower the section amounts to the limit in the utility"})
    if not itr1["PersonalInfo"].get("PAN"):
        warnings.append({"code": "no_pan", "message": "PAN not found in the documents"})

    check = {"eligible": not reasons, "reasons": reasons, "warnings": warnings, "regime": regime,
             "recommended_regime": cmp.recommended,
             "to_complete": [{"code": c, "message": m} for c, m in TO_COMPLETE],
             "totals": {"gross_total_income": gti, "deductions": chap, "total_income": taxable, "tax": total_tax,
                        "tds": tds_sal + tds_oth, "refund": rupees(side.refund_due),
                        "payable": rupees(side.balance_payable)}}
    check.update(validate(itr))
    return {"itr": itr, "check": check}


def _schema_file():
    files = sorted(SCHEMA_DIR.glob("*.json")) if SCHEMA_DIR.is_dir() else []
    itr1 = [p for p in files if "ITR1" in p.stem.upper().replace("-", "").replace("_", "").replace(" ", "")]
    return (itr1 or files or [None])[-1]


def validate(itr):
    """against the official schema when it is present in taxsync/itr/schema/"""
    f = _schema_file()
    if f is None:
        return {"validated": False, "schema": None,
                "schema_note": "official ITR-1 schema not installed - the layout follows the published ITR-1 schema "
                               "but was not checked against the AY 2026-27 file"}
    try:
        import jsonschema
    except ImportError:
        return {"validated": False, "schema": f.name, "schema_note": "pip install jsonschema to validate"}
    schema = json.loads(f.read_text(encoding="utf-8"))
    cls = jsonschema.validators.validator_for(schema)
    errors = sorted(cls(schema).iter_errors(json.loads(json.dumps(itr, default=_plain))), key=lambda e: list(e.path))
    return {"validated": True, "schema": f.name, "valid": not errors,
            "schema_errors": [{"path": "/".join(str(p) for p in e.path), "message": e.message[:300]} for e in errors[:50]],
            "schema_error_count": len(errors)}


def _plain(x):
    return int(x) if isinstance(x, Decimal) else str(x)
