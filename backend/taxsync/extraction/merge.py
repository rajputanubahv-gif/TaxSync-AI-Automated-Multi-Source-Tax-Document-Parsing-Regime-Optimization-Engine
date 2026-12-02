"""Merge LayoutLMv3 (primary) and spaCy (backup) spans.

LayoutLMv3 scored 93.9% span-F1 on unseen layouts, spaCy 83.1%, so LayoutLMv3 decides.
spaCy is used only
  * for single-value header fields where spaCy is reliable, and only when LayoutLMv3 found nothing usable,
  * as a second opinion: a LayoutLMv3 span that spaCy also found exactly is marked agreed=True.
Table fields (rows of 26AS / bank / Form 16 quarters) always come from LayoutLMv3.
Fields where spaCy was weak on unseen layouts (ACCOUNT_NO 0%, OPENING_BALANCE 6%, CREDIT 36%, ACCOUNT_NAME 43%)
are never taken from spaCy.
"""
import re

MIN_LAYOUT_CONF = 0.40

SPACY_BACKUP_FIELDS = {
    "EMPLOYER_NAME", "EMPLOYEE_NAME", "DEDUCTOR_PAN", "EMPLOYEE_PAN", "TAN", "CERT_NO",
    "ASSESSMENT_YEAR", "PERIOD_FROM", "PERIOD_TO",
    "ASSESSEE_NAME", "PAN", "FINANCIAL_YEAR",
    "BRANCH", "STMT_FROM", "STMT_TO",
}


def _key(text):
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def merge_spans(layout_spans, spacy_spans):
    kept = [dict(s) for s in layout_spans if (s["conf"] or 0) >= MIN_LAYOUT_CONF]
    spacy_by_field = {}
    for s in spacy_spans:
        spacy_by_field.setdefault(s["field"], []).append(s)

    for s in kept:                                         # second opinion
        s["agreed"] = any(_key(x["text"]) == _key(s["text"]) for x in spacy_by_field.get(s["field"], []))

    found = {s["field"] for s in kept}
    for field in SPACY_BACKUP_FIELDS - found:              # backup for missing header fields
        for s in spacy_by_field.get(field, [])[:1]:
            kept.append({**s, "agreed": False})

    kept.sort(key=lambda s: (s["page"], s["box"][1], s["box"][0]))
    return kept
