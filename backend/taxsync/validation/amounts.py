"""Money parsing for OCR text: Indian (1,23,456.00) and western (123,456.00) grouping, Rs./INR/₹,
Dr/Cr, minus signs, brackets, and common OCR slips (O->0, l->1, '2.427,770.00')."""
import re
from decimal import Decimal, InvalidOperation

_OCR_DIGIT = str.maketrans({"O": "0", "o": "0", "D": "0", "l": "1", "I": "1", "i": "1", "|": "1", "!": "1",
                            "S": "5", "$": "5", "B": "8"})


def parse_amount(text):
    """-> (Decimal amount >= 0, is_negative) or (None, False)."""
    if text is None:
        return None, False
    s = str(text).strip()
    neg = bool(re.match(r"^\(?\s*[-−–]", s)) or s.endswith("-") or (s.startswith("(") and s.endswith(")")) \
        or bool(re.search(r"\bDR\.?\b", s, re.I))
    s = re.sub(r"(?i)\b(rs|inr|cr|dr)\b\.*|₹", "", s)
    s = re.sub(r"(?<=[\d,.:;])[OoDlIi|!SB$]|[OoDlIi|!SB$](?=[\d,.:;])", lambda m: m.group(0).translate(_OCR_DIGIT), s)
    s = re.sub(r"[^\d.,:;]", "", s).strip(".,:;")
    if not re.search(r"\d", s):
        return None, False
    whole, frac = s, ""
    m = re.search(r"[.:;](\d{1,2})$", s) or re.search(r"(?<=\d{3}),(\d{2})$", s)
    if m:                                    # '.00', ':00' always decimals; ',00' only after a 3-digit group
        whole, frac = s[:m.start()], m.group(1)
    whole = re.sub(r"[.,:;]", "", whole)
    try:
        val = Decimal(f"{whole or '0'}.{frac or '0'}")
    except InvalidOperation:
        return None, False
    return val.quantize(Decimal("0.01")), neg


def amount(text):
    """just the Decimal (sign ignored) or None"""
    return parse_amount(text)[0]
