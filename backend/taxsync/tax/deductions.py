"""Deductions WITHOUT the user typing: what the documents already tell us, and what to ask when they can't.

Sources, most trusted first:
  verified   Form 16 Part B amounts whose arithmetic the employer's own totals confirm -> used directly
  auto       computed from the documents (80TTA/80TTB from interest found in the bank statement / 26AS)
  suggested  Part B amounts that could not be cross-checked, and payments found in the bank statement
             (LIC, PPF, ELSS, health insurance, NPS, donations ...) -> shown pre-filled, the user confirms
  user       anything the user typed or confirmed - always wins
Only the user knows about payments that are in no document (cash donations, a policy paid from another
account), so 'questions' lists short yes/no prompts instead of a long empty form.
"""
import re
from decimal import Decimal

from taxsync.extraction.part_b import deductions_from_part_b

D0 = Decimal(0)
LIMITS = {"80c": 150000, "80ccd_1b": 50000, "80tta": 10000, "80ttb": 50000}
LABELS = {"80c": "80C (LIC, PPF, ELSS, EPF, tuition ...)", "80ccd_1b": "80CCD(1B) own NPS",
          "80d": "80D health insurance (self/family)", "80d_parents": "80D health insurance (parents)",
          "80e": "80E education-loan interest", "80g": "80G donations", "80tta": "80TTA / 80TTB interest",
          "professional_tax": "Professional tax"}

# bank-statement debit descriptions -> section (word boundaries on purpose: 'LIC' must not match 'PUBLIC')
BANK_RULES = [
    ("80c", r"\bLIC\b|LIFE\s*INS|JEEVAN|\bPPF\b|PUBLIC PROVIDENT|\bELSS\b|TAX\s*SAVER|SUKANYA|\bSSY\b|\bNSC\b|"
            r"TUITION|SCHOOL FEE"),
    ("80d", r"HEALTH\s*INS|MEDICLAIM|STAR\s*HEALTH|CARE\s*HEALTH|NIVA\s*BUPA|MAX\s*BUPA|HDFC\s*ERGO|"
            r"ICICI\s*LOMBARD\s*HEALTH|ADITYA\s*BIRLA\s*HEALTH|PREVENTIVE\s*HEALTH"),
    ("80ccd_1b", r"\bNPS\b|PFRDA|PENSION\s*SYSTEM|NPS\s*TRUST"),
    ("80g", r"DONATION|PM\s*CARES|PMNRF|\bCRY\b|GIVE\s*INDIA|AKSHAYA|CHARIT"),
    ("80e", r"EDU(CATION)?\s*LOAN"),
]
_BANK = [(k, re.compile(p, re.I)) for k, p in BANK_RULES]


def _v(rec, field):
    return ((rec.get("fields") or {}).get(field) or {}).get("value")


def suggest_deductions(records, user_inputs=None):
    user_inputs = user_inputs or {}
    senior = user_inputs.get("age_band", "below_60") != "below_60"
    values, prompts, questions = {}, [], []

    def put(key, value, status, source, evidence=None):
        cur = values.get(key)
        rank = {"user": 4, "verified": 3, "auto": 2, "suggested": 1}
        if cur is None or rank[status] > rank[cur["status"]]:
            values[key] = {"value": value, "status": status, "source": source, "label": LABELS.get(key, key),
                           "evidence": evidence or []}

    # ---- Form 16 Part B
    f16 = [r for r in records if r["doc_type"] == "form16"]
    with_b = [r for r in f16 if r.get("part_b")]
    for r in with_b:
        for key, d in deductions_from_part_b(r["part_b"]).items():
            put(key, d["value"], "verified" if d["verified"] else "suggested",
                "Form 16 Part B" + ("" if d["verified"] else " (totals did not cross-check - please confirm)"),
                [d["label"]])
    if f16 and not with_b:
        prompts.append("Your Form 16 has only Part A. Upload Part B too (usually the next pages of the same PDF "
                       "from your employer) - it contains 80C, 80D, HRA and professional tax, so you would not "
                       "need to type them.")
    regimes = {r["part_b"].get("regime_opted") for r in with_b if r["part_b"].get("regime_opted")}

    # ---- bank statement payments
    bank = [r for r in records if r["doc_type"] == "bank_statement"]
    found = {}
    for b in bank:
        for t in b["bank_statement"].get("transactions", []):
            if t.get("kind") != "debit" or not t.get("description") or not t.get("amount"):
                continue
            for key, rx in _BANK:
                if rx.search(t["description"]):
                    found.setdefault(key, []).append(t)
                    break
    for key, txns in found.items():
        total = sum((t["amount"] for t in txns), D0)
        if key in LIMITS:
            total = min(total, Decimal(LIMITS[key]))
        ev = [f"{t['description'][:40]}  Rs. {t['amount']}" for t in txns[:6]]
        if key == "80e":
            questions.append("Your bank statement shows education-loan payments. Only the INTEREST part is "
                             "deductible (80E) - enter it from the bank's interest certificate.")
            continue
        put(key, total, "suggested", "bank statement payments (please confirm)", ev)

    # ---- interest -> 80TTA (savings, below 60) / 80TTB (all deposit interest, senior citizens)
    sb = sum((b["bank_statement"].get("savings_interest") or D0 for b in bank), D0)
    fd = sum((row.get("amount_paid") or D0 for x in records if x["doc_type"] == "form26as"
              for d in x["form26as"]["deductors"] for row in d["rows"]
              if (row.get("section") or "").upper().startswith("194A")), D0)
    if senior and (sb or fd):
        put("80tta", min(sb + fd, Decimal(LIMITS["80ttb"])), "auto", "80TTB: interest found in bank statement / 26AS")
    elif sb:
        put("80tta", min(sb, Decimal(LIMITS["80tta"])), "auto", "80TTA: savings interest in bank statement")

    # ---- user-entered values win. A blank or 0 means "nothing entered", NOT "override the document with 0"
    # (a form or a CLI sends 0 for every empty box). To really remove a document value, send it as "none".
    for key, val in user_inputs.items():
        if key not in LABELS or val in (None, ""):
            continue
        if str(val).strip().lower() == "none":
            put(key, D0, "user", "removed by you")
            continue
        try:
            amt = Decimal(str(val))
        except Exception:
            continue
        if amt > 0:
            put(key, amt, "user", "entered by you")

    # ---- short questions only about what no document can show
    have = {k for k, v in values.items() if v["value"]}
    if "80c" not in have:
        questions.append("Did you pay LIC premium, PPF, ELSS, tuition fees or home-loan principal "
                         "that is not in your Form 16? (80C, up to Rs. 1,50,000)")
    if "80d" not in have:
        questions.append("Did you pay health insurance for yourself/family? (80D)")
    if "80d_parents" not in have:
        questions.append("Did you pay health insurance for your parents? (80D, extra limit)")
    questions.append("Any donations with an 80G receipt, or education-loan interest certificate (80E)?")

    note = None
    if regimes == {"new"}:
        note = ("Your employer computed TDS under the NEW regime (default). Deductions like 80C/80D only matter "
                "if the OLD regime turns out cheaper - we compare both for you.")
    return {"values": values, "prompts": prompts, "questions": questions, "note": note,
            "employer_regime": next(iter(regimes)) if len(regimes) == 1 else None}


def resolved_inputs(records, user_inputs=None):
    """numbers the tax engine uses: user > verified Part B > auto. 'suggested' values are NOT used until the
    user confirms them (the frontend then sends them as user inputs)."""
    s = suggest_deductions(records, user_inputs)
    out = {k: v for k, v in (user_inputs or {}).items() if k in ("age_band", "parents_senior")}
    used = {}
    for key, v in s["values"].items():
        if v["status"] in ("user", "verified", "auto"):
            out[key] = v["value"]
            used[key] = v
    return out, used, s
