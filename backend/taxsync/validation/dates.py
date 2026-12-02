"""Date and year-range parsing for OCR text."""
import re
from datetime import date, datetime

FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d/%m/%y",
           "%d-%m-%y", "%d %B %Y", "%d-%B-%Y", "%b %d %Y", "%Y/%m/%d", "%d%b%Y"]
_FIX = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1"})


def parse_date(text):
    """-> datetime.date or None"""
    if not text:
        return None
    s = str(text).strip().strip(".,:;")
    s = re.sub(r"\s*([/\-.])\s*", r"\1", s)                 # '21 - Jun - 2021' -> '21-Jun-2021'
    s = re.sub(r"[—–]", "-", s)
    s = re.sub(r",", " ", s)
    s = re.sub(r"\s+", " ", s)
    candidates = [s, re.sub(r"(?<=\d)[OolI|]|[OolI|](?=\d)", lambda m: m.group(0).translate(_FIX), s)]
    for c in candidates:
        for f in FORMATS:
            try:
                d = datetime.strptime(c, f).date()
                if 1990 <= d.year <= 2100:
                    return d
            except ValueError:
                pass
    return None


def parse_year_range(text):
    """'2024-25', '2024-2025', '2024 - 25', '2024—25' -> '2024-25' (or None if the years are not consecutive)."""
    if not text:
        return None
    s = str(text).translate(_FIX)
    m = re.search(r"(20\d{2})\s*[-—–/ ]\s*(\d{2,4})", s)
    if not m:
        return None
    y1, y2 = int(m.group(1)), m.group(2)
    y2 = int(y2) if len(y2) == 4 else (y1 // 100) * 100 + int(y2)
    return f"{y1}-{str(y2)[-2:]}" if y2 == y1 + 1 else None


def fy_bounds(fy):
    """'2025-26' -> (date(2025,4,1), date(2026,3,31))"""
    y = int(fy[:4])
    return date(y, 4, 1), date(y + 1, 3, 31)


def ay_to_fy(ay):
    y = int(ay[:4]) - 1
    return f"{y}-{str(y + 1)[-2:]}"


def fy_to_ay(fy):
    y = int(fy[:4]) + 1
    return f"{y}-{str(y + 1)[-2:]}"
