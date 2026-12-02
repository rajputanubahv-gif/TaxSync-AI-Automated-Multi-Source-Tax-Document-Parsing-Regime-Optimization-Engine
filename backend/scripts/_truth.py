"""Helpers shared by the test scripts: compare extracted fields with the *_truth.json of a sample.
A field is only checked when its true value is actually printed on the page (some layouts leave fields out)."""
import json
import re
from collections import defaultdict

MONEY = {"AMOUNT_PAID", "TDS_DEDUCTED", "TDS_DEPOSITED", "OPENING_BALANCE", "TOTAL_TAX"}


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def amount(s):
    s = re.sub(r"[^\d.]", "", str(s))
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def expected(t):
    d = t["doc_type"]
    if d == "form16":
        return {"CERT_NO": [t["cert_no"]], "TAN": [t["tan"]], "DEDUCTOR_PAN": [t["deductor_pan"]],
                "EMPLOYEE_PAN": [t["employee_pan"]], "ASSESSMENT_YEAR": [t["ay"]],
                "EMPLOYER_NAME": [t["employer"]["name"]], "EMPLOYEE_NAME": [t["employee"]["name"]],
                "AMOUNT_PAID": [t["total_paid"]] + [q["paid"] for q in t["quarters"]],
                "TDS_DEDUCTED": [t["total_ded"]] + [q["ded"] for q in t["quarters"]]}
    if d == "form26as":
        dd = t["deductors"]
        return {"PAN": [t["pan"]], "ASSESSEE_NAME": [t["name"]], "FINANCIAL_YEAR": [t["fy"]],
                "DEDUCTOR_NAME": [x["name"] for x in dd], "TAN": [x["tan"] for x in dd]}
    if d == "bank_statement":
        return {"ACCOUNT_NAME": [t["name"]], "ACCOUNT_NO": [t["acct"]], "BRANCH": [t["branch"]],
                "OPENING_BALANCE": [t["opening"]]}
    return {}


def printed(field, truths, page_text):
    """is any true value visible in the OCR text? (amounts compared as numbers)"""
    if field in MONEY:
        nums = {amount(x) for x in re.findall(r"[\d,]+\.\d{2}|\d[\d,]*", page_text)}
        return any(round(float(v), 2) in nums for v in truths)
    compact = norm(page_text)
    return any(norm(v) in compact for v in truths)


def matches(field, pred, truths):
    if field in MONEY:
        return amount(pred) in {round(float(v), 2) for v in truths}
    return norm(pred) in {norm(v) for v in truths}


def check(spans, truth_file, page_text, indent="   "):
    """prints one line per field, returns (hits, checked)."""
    if not truth_file.exists():
        return 0, 0
    by_field = defaultdict(list)
    for s in spans:
        by_field[s["field"]].append(s["text"])
    hits = checked = 0
    for field, truths in expected(json.loads(truth_file.read_text(encoding="utf-8"))).items():
        preds = by_field.get(field, [])
        if not printed(field, truths, page_text):
            print(f"{indent}{field:16} --    not printed on this layout (skipped)")
            continue
        ok = any(matches(field, p, truths) for p in preds)
        hits += ok
        checked += 1
        print(f"{indent}{field:16} {'OK' if ok else 'MISS':5} predicted={preds[:2]}  true={[str(x) for x in truths[:2]]}")
    return hits, checked
