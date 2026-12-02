"""OCR keyword check for the document type - a second opinion next to the CNN.

Text is lower-cased and all spaces removed before matching, so "Form No. 16" and "FormNo.16" match the same way.
Strong phrases (weight 3) are document titles / phrases that only appear on that document.
Weak phrases (weight 1) are typical field names. A class is reported only when the evidence is clear.
"""
import re

PATTERNS = {
    "form16": {
        3: [r"formno\.?,?16(?![0-9a])", r"form-?16(?![0-9a])", r"certificateoftaxdeductedatsourceonsalary",
            r"certificateundersection203(?!aa)", r"seerule31",
            r"detailsofsalarypaid", r"chaptervi-?a"],
        1: [r"\(?part-?a\)?", r"part-?b", r"17\(1\)", r"16\(ia\)", r"panofthedeductor", r"panoftheemployee", r"tanofthedeductor",
            r"amountpaid/?credited", r"cit\(tds\)", r"bsrcode", r"challan"],
    },
    "form26as": {
        3: [r"26as", r"annualtaxstatement", r"203aa", r"taxcreditstatement", r"annualinformation",
            r"currentstatusofpan", r"nameofassessee"],
        1: [r"activeandoperative", r"assessee", r"bookingdate", r"transactiondate", r"partc", r"tdsdeposited"],
    },
    "bank_statement": {
        3: [r"[oc0q]pening?bal", r"closingbal", r"statementofaccount", r"accountstatement", r"passbook",
            r"accountsummary", r"a/cname", r"a/cno"],
        1: [r"withdrawal", r"deposit", r"valuedate", r"chequeno", r"particulars", r"ifsc", r"balance",
            r"debit", r"credit", r"txn", r"savingsbank", r"branch"],
    },
}
_COMPILED = {c: {w: [re.compile(p) for p in ps] for w, ps in d.items()} for c, d in PATTERNS.items()}

MIN_SCORE = 4          # at least one title phrase + one field phrase (or two titles)
MARGIN = 2.0           # winner must have at least 2x the score of the runner-up


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", text.lower())


def keyword_scores(text: str) -> dict:
    t = normalize(text)
    scores = {}
    for cls, groups in _COMPILED.items():
        s = 0
        for weight, pats in groups.items():
            s += weight * sum(1 for p in pats if p.search(t))
        scores[cls] = s
    return scores


def keyword_vote(text: str):
    """-> (doc_type or None, scores)"""
    sc = keyword_scores(text)
    ranked = sorted(sc.items(), key=lambda kv: kv[1], reverse=True)
    (top, s1), (_, s2) = ranked[0], ranked[1]
    if s1 >= MIN_SCORE and s1 >= MARGIN * max(s2, 1):
        return top, sc
    return None, sc
