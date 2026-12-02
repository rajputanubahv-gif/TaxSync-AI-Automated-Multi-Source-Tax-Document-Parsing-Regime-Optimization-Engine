"""PAN / TAN cleaning (OCR character fixes by position) and format checks."""
import re

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
TAN_RE = re.compile(r"^[A-Z]{4}[0-9]{5}[A-Z]$")
TO_LETTER = {"0": "O", "1": "I", "2": "Z", "3": "B", "4": "A", "5": "S", "6": "G", "7": "T", "8": "B", "9": "G"}
TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "U": "0", "I": "1", "L": "1", "T": "7", "Z": "2", "S": "5",
            "B": "8", "G": "6", "A": "4"}
PATTERNS = {"PAN": "LLLLLDDDDL", "TAN": "LLLLDDDDDL"}


# punctuation that OCR produces instead of a letter (only used when the plain cleaning gives the wrong length)
PUNCT_TO_LETTER = {")": "J", "]": "J", "}": "J", "(": "C", "[": "C", "{": "C", "$": "S", "!": "I", "@": "Q", "€": "E"}


def _fit(s, pat):
    out = []
    for ch, p in zip(s, pat):
        if p == "L" and ch.isdigit():
            ch = TO_LETTER.get(ch, ch)
        elif p == "D" and not ch.isdigit():
            ch = TO_DIGIT.get(ch, ch)
        out.append(ch)
    return "".join(out)


def clean_id(text, kind):
    """kind 'PAN' or 'TAN' -> (cleaned_value, is_valid). Fixes OCR mix-ups like 0/O, 1/I, 5/S by position,
    and 'SIYC)1723T' -> 'SIYCJ1723T' (punctuation read instead of a letter)."""
    pat = PATTERNS[kind]
    rx = PAN_RE if kind == "PAN" else TAN_RE
    raw = str(text).strip().upper().replace("|", "I")
    s = re.sub(r"[^A-Z0-9]", "", raw)
    if len(s) != len(pat):
        s2 = re.sub(r"[^A-Z0-9]", "", "".join(PUNCT_TO_LETTER.get(ch, ch) for ch in raw.strip(".,:;~-_ ")))
        if len(s2) == len(pat):
            s = s2
    if len(s) != len(pat):
        return s, False
    v = _fit(s, pat)
    return v, bool(rx.match(v))


def id_kind(text):
    """'PAN', 'TAN' or None - which format does this value fit (after cleaning)?"""
    for kind in ("PAN", "TAN"):
        if clean_id(text, kind)[1]:
            return kind
    return None


def pan_holder_type(pan):
    """4th character of a PAN: P = individual, C = company, F = firm/LLP, H = HUF ..."""
    return {"P": "individual", "C": "company", "F": "firm/LLP", "H": "HUF", "A": "AOP", "T": "trust",
            "B": "BOI", "L": "local authority", "J": "artificial juridical person", "G": "government"}.get(
        pan[3] if len(pan) == 10 else "", "unknown")
