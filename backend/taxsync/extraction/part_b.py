"""Form 16 Part B (Annexure) reader - rules, no trained model.

Part B row labels are fixed by Rule 31 ('Salary as per provisions contained in section 17(1)',
'Standard deduction under section 16(ia)', '... under section 80C', 'Total taxable income' ...).
So: OCR lines -> logical rows (row markers '1', '(a)', '10' start a row; wrapped label lines are joined)
-> each row's label matched to an item -> the row's right-most amount.
Then the employer's own arithmetic is re-checked (gross - exemptions = salary, GTI - VI-A = taxable ...).
Items that take part in a passing check are 'verified' and can be used without asking the user;
everything else is only 'suggested'. When a check fails, other amounts printed on the involved rows are
tried (e.g. 'gross' instead of 'deductible' column) before giving up.
"""
import copy
import itertools
import re
from collections import Counter
from decimal import Decimal

import cv2
import numpy as np

from taxsync.validation.amounts import amount

TOL = Decimal("1.00")
ROUND_TOL = Decimal("10.00")            # taxable income is rounded to the nearest 10 (s.288A)

PART_B_KEYS = [r"partb", r"annexure", r"detailsofsalarypaid", r"chaptervi-?a", r"17\(1\)", r"16\(ia\)",
               r"grosstotalincome", r"totaltaxableincome", r"incomechargeableundertheheadsalaries"]

# (item, regex on the normalised label). Order matters: specific before general.
ITEMS = [
    ("sal_17_1", r"17\(1\)"),
    ("perq_17_2", r"17\(2\)|valueofperquisites"),
    ("profit_17_3", r"17\(3\)|profitsinlieu"),
    ("other_employer", r"otheremployer"),
    ("exempt_total", r"totalamountofexemption|totalexemption"),
    ("lta_10_5", r"10\(5\)|travelconcession"),
    ("hra_10_13a", r"10\(13a\)|houserentallowance"),
    ("salary_current", r"salaryreceivedfromcurrentemployer"),
    ("sec16_total", r"totalamountofdeductionsundersection16|totaldeductionsu/?s16"),
    ("std_deduction", r"standarddeduction|16\(ia\)"),
    ("entertainment", r"entertainmentallowance|16\(ii\)"),
    ("professional_tax", r"taxonemployment|professionaltax|16\(iii\)"),
    ("salary_income", r"incomechargeableundertheheadsalar"),
    ("house_property", r"houseproperty"),
    ("other_sources_income", r"othersources"),
    ("other_income_total", r"totalamountofotherincome"),
    ("gti", r"grosstotalincome"),
    ("d80c_group", r"80c,?80cccand80ccd|80c\+80ccc\+80ccd"),
    ("d80ccd_1b", r"80ccd\(?1b\)?"),
    ("d80ccd_2", r"80ccd\(?2\)?"),
    ("d80ccd_1", r"80ccd\(?1\)?"),
    ("d80ccc", r"80ccc"),
    ("d80c", r"80c(?![a-z0-9])"),
    ("d80d", r"80d(?![a-z0-9])"),
    ("d80e", r"80e(?![a-z0-9])"),
    ("d80g", r"80g(?![a-z0-9])"),
    ("d80tta", r"80tta"),
    ("d80ttb", r"80ttb"),
    ("via_total", r"aggregateofdeductible|totaldeductionsunderchaptervi|aggregatededuct"),
    ("taxable_income", r"totaltaxableincome"),
    ("tax_on_income", r"taxontotalincome"),
    ("rebate_87a", r"87a"),
    ("surcharge", r"surcharge"),
    ("cess", r"healthandeducationcess|educationcess"),
    ("relief_89", r"relief.*89|89\)"),
    ("net_tax_payable", r"nettaxpayable"),
    ("tax_payable", r"taxpayable"),
]
_ITEMS = [(k, re.compile(p)) for k, p in ITEMS]
MONEY_RE = re.compile(r"^\(?[-−]?(\d{1,3}([,.;:]\d{2,3})+|\d+)[.,:]\d{2}\)?[.,]?$|^\(?\d{1,3}(,\d{2,3})+\)?$")
MARKER_RE = re.compile(r"^\(?([0-9]{1,2}|[a-z]|[ivx]{1,4})[).]?$", re.I)

MIN_AMOUNT = 50                 # no Part B row is a few rupees; such numbers are scan specks
SALARY_CHAIN = ("salary_current", "salary_income", "gti")
CAPS = {"d80c_group": 150000, "d80c": 150000, "d80ccd_1b": 50000, "d80d": 100000, "d80tta": 10000,
        "d80ttb": 50000, "std_deduction": 75000, "professional_tax": 2500}


def _norm(s):
    return re.sub(r"[\s\"'“”‘’`]+", "", s.lower())


def looks_like_part_b(text):
    t = _norm(text)
    return sum(1 for p in PART_B_KEYS if re.search(p, t)) >= 3


def _merge_split_numbers(ws):
    """OCR often cuts '10,06,000.00' into '10,' and '06,000.00' (monospace fonts, wide letter spacing)."""
    out = []
    for w in ws:
        if out and re.match(r"^\d{1,3}[,.]$", out[-1]["text"]) and re.match(r"^\d{2,3}[,.]", w["text"]) \
                and w["box"][0] - out[-1]["box"][2] < 2.5 * (w["box"][3] - w["box"][1]):
            prev = out.pop()
            w = {**w, "text": prev["text"] + w["text"], "box": [prev["box"][0], min(prev["box"][1], w["box"][1]),
                                                                 w["box"][2], max(prev["box"][3], w["box"][3])]}
        out.append(w)
    return out


def _rows(words, page_width):
    """OCR lines -> logical rows. A row starts with a row marker ('1', '(a)', 'ii') printed in the marker column;
    any other line without an amount is the wrapped rest of the previous row's label."""
    lines = {}
    for w in words:
        lines.setdefault(tuple(w["line"]), []).append(w)
    ordered = [sorted(ws, key=lambda x: x["box"][0]) for ws in sorted(lines.values(),
                                                                       key=lambda ws: min(x["box"][1] for x in ws))]
    is_money = lambda x: bool(MONEY_RE.match(x["text"].strip()))
    firsts = [ws[0]["box"][0] for ws in ordered if ws and MARKER_RE.match(ws[0]["text"]) and len(ws) > 1]
    marker_x = None
    if firsts:                                              # the left-most cluster of marker positions
        lo = min(firsts)
        cluster = [x for x in firsts if x - lo < 0.02 * page_width]
        marker_x = sum(cluster) / len(cluster)
    rows = []
    for ws in ordered:
        ws = _merge_split_numbers(ws)
        amounts = [(x["box"][0], amount(x["text"]), x["text"]) for x in ws if is_money(x)]
        label_ws = [x for x in ws if not is_money(x)]
        starts_marker = bool(label_ws) and marker_x is not None and bool(MARKER_RE.match(label_ws[0]["text"])) \
            and abs(label_ws[0]["box"][0] - marker_x) < 0.015 * page_width
        label = " ".join(x["text"] for x in (label_ws[1:] if starts_marker else label_ws))
        if rows and not starts_marker and not amounts:
            rows[-1]["label"] = (rows[-1]["label"] + " " + label).strip()      # wrapped label continues
            continue
        rows.append({"label": label, "amounts": [a for a in sorted(amounts) if a[1] is not None],
                     "y": min(x["box"][1] for x in ws)})
    return rows


def _collect(words, page_width):
    """OCR / text-layer words -> raw items (not yet checked) and the regime line"""
    rows = _rows(words, page_width)
    items, regime = {}, None
    for r in rows:
        lab = _norm(r["label"])
        if "115bac" in lab:
            regime = "old" if re.search(r"yes", lab) else ("new" if re.search(r"no(?![a-z])", lab) else None)
            continue
        if not r["amounts"]:
            continue
        key = next((k for k, rx in _ITEMS if rx.search(lab)), None)
        if key is None and lab.strip(".:") in ("total", "grosssalary", "grosssalarytotal") and "gross_total" not in items:
            key = "gross_total"                                    # row 1(d) is just called 'Total'
        if key is None or key in items:
            continue
        cands = [a[1] for a in reversed(r["amounts"])]          # right-most first = 'deductible' / total column
        cands = [c for c in cands if not 0 < abs(c) < MIN_AMOUNT]   # '6.00', '9.00': specks read as numbers
        if not cands:
            continue
        items[key] = {"value": cands[0], "candidates": cands, "raw": " ".join(a[2] for a in r["amounts"]),
                      "label": r["label"][:90], "verified": False}
    return items, regime


def _finish(items, regime):
    """employer's arithmetic + legal limits -> what is trusted"""
    checks = _verify(items)
    gross = items.get("gross_total", items.get("sal_17_1", {})).get("value") or 0
    zero = [k for k in SALARY_CHAIN if k in items and (items[k]["value"] or 0) <= 0]
    if gross > 0 and zero:                       # a paid salary cannot end in zero income: the reading is broken
        checks.append({"name": "salary chain is positive", "ok": False, "items": zero, "detail": f"{', '.join(zero)} read as 0"})
        for k in items:
            items[k]["verified"] = False
    for k, cap in CAPS.items():
        if k in items and items[k]["value"] is not None and items[k]["value"] > cap:
            checks.append({"name": f"{k} limit", "ok": False, "detail": f"{items[k]['value']} > legal limit {cap}"})
            items[k]["verified"] = False
    if regime is None and "std_deduction" in items:                # 75,000 only exists in the new regime
        regime = "new" if items["std_deduction"]["value"] == 75000 else (
            "old" if items["std_deduction"]["value"] == 50000 else None)
    real = [c for c in checks if c["ok"] is not None]
    return {"items": items, "checks": checks, "regime_opted": regime,
            "verified": bool(real) and all(c["ok"] for c in real)}


def read_part_b(words, page_width):
    """-> {"items": {item: {"value", "candidates", "raw", "verified"}}, "checks": [...], "regime_opted": ...}"""
    return _finish(*_collect(words, page_width))


def _merge(reads):
    """Several readings of the same page (OCR at different sizes / after straightening). A scan often loses a
    different row in each reading, so the union recovers rows; the most frequent value of a row comes first and
    the others stay as candidates. Nothing is trusted here - the arithmetic checks still decide."""
    order, merged = [], {}
    for items, _ in reads:
        order += [k for k in items if k not in order]
    for k in order:
        its = [items[k] for items, _ in reads if k in items]
        votes = Counter(it["value"] for it in its if it["value"] is not None)
        cands = []
        for v in [v for v, _ in votes.most_common()] + [c for it in its for c in it["candidates"]]:
            if v is not None and v not in cands:
                cands.append(v)
        if not cands:
            continue
        base = next((it for it in its if it["value"] == cands[0]), its[0])
        merged[k] = {"value": cands[0], "candidates": cands[:4], "raw": base["raw"], "label": base["label"], "verified": False}
    regimes = Counter(rg for _, rg in reads if rg)
    return merged, (regimes.most_common(1)[0][0] if regimes else None)


def _verify(items):
    """employer's arithmetic; each check: (name, [plus items], [minus items], result item, tolerance)"""
    via_parts = (["d80c_group"] if "d80c_group" in items else ["d80c", "d80ccc", "d80ccd_1"]) + \
        ["d80ccd_1b", "d80ccd_2", "d80d", "d80e", "d80g", "d80tta", "d80ttb"]
    rules = [
        ("gross salary = 17(1)+17(2)+17(3)", ["sal_17_1", "perq_17_2", "profit_17_3"], [], "gross_total", TOL),
        ("salary from employer = gross - exemptions", ["gross_total"], ["exempt_total"], "salary_current", TOL),
        ("exemptions add up", ["lta_10_5", "hra_10_13a"], [], "exempt_total", TOL),
        ("section 16 adds up", ["std_deduction", "entertainment", "professional_tax"], [], "sec16_total", TOL),
        ("income from salary = salary + other employer - sec 16", ["salary_current", "other_employer"],
         ["sec16_total"], "salary_income", TOL),
        ("gross total income = salary + other income", ["salary_income", "other_income_total"], [], "gti", TOL),
        ("Chapter VI-A adds up", via_parts, [], "via_total", TOL),
        ("taxable = GTI - VI-A (rounded to 10)", ["gti"], ["via_total"], "taxable_income", ROUND_TOL),
    ]
    checks = []
    for name, plus, minus, result, tol in rules:
        if result not in items or not any(k in items for k in plus):
            continue
        present = [k for k in plus + minus + [result] if k in items]
        best = None
        pools = [items[k]["candidates"][:3] for k in present]
        for combo in itertools.islice(itertools.product(*pools), 400):
            v = dict(zip(present, combo))
            calc = sum((v.get(k) or 0 for k in plus), Decimal(0)) - sum((v.get(k) or 0 for k in minus), Decimal(0))
            if abs(calc - (v[result] or 0)) <= tol:
                best = v
                break
        if best and all((x or 0) == 0 for x in best.values()):
            # 0 = 0 + 0 proves nothing (a whole block can be missed by OCR) -> neutral, verifies nothing
            checks.append({"name": name, "ok": None, "items": present, "detail": "all amounts zero"})
        elif best:
            for k, val in best.items():
                items[k]["value"] = val
            checks.append({"name": name, "ok": True, "items": present})
        else:
            v = {k: items[k]["value"] for k in present}
            calc = sum((v.get(k) or 0 for k in plus), Decimal(0)) - sum((v.get(k) or 0 for k in minus), Decimal(0))
            checks.append({"name": name, "ok": False, "items": present,
                           "detail": f"computed {calc}, printed {v[result]}"})
    # an amount is trusted only if every check it takes part in passes (two wrong numbers can agree by accident,
    # e.g. GTI and taxable income both missing the same leading digit)
    for k in items:
        involved = [c for c in checks if k in c["items"] and c["ok"] is not None]
        items[k]["verified"] = bool(involved) and all(c["ok"] for c in involved)
    return checks


DEDUCTION_MAP = {"80c": ["d80c_group", "d80c"], "80ccd_1b": ["d80ccd_1b"], "80d": ["d80d"], "80e": ["d80e"],
                 "80g": ["d80g"], "80tta": ["d80tta", "d80ttb"], "professional_tax": ["professional_tax"]}


def deductions_from_part_b(pb):
    """Part B result -> {input_key: {"value", "verified", "label"}} for the deductions form.
    'verified' (used without asking) needs the item's own checks to pass AND, for OCR'd pages, every other
    check on the page too - on 120 noisy synthetic scans that left no wrong deduction marked verified."""
    page_ok = pb.get("verified") or pb.get("read_from") == "pdf text layer"
    out = {}
    for key, items in DEDUCTION_MAP.items():
        for it in items:
            x = pb["items"].get(it)
            v = Decimal(str(x["value"])) if x and x.get("value") not in (None, "") else None
            if v is not None and v >= 1:
                out[key] = {"value": v.quantize(Decimal("1")), "verified": bool(x["verified"] and page_ok),
                            "label": x["label"]}
                break
    return out


def _score(pb):
    ok = sum(1 for c in pb["checks"] if c["ok"])
    bad = sum(1 for c in pb["checks"] if c["ok"] is False)
    return (ok, -bad, sum(i["verified"] for i in pb["items"].values()), len(pb["items"]))


def _skew_angle(gray):
    """small rotation of a scanned page (degrees), from the angle that makes text rows sharpest"""
    h, w = gray.shape
    k = 900 / max(w, 1)
    small = cv2.resize(gray, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else gray
    ink = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    sh, sw = ink.shape
    best, best_a = -1.0, 0.0
    for a in [x / 4 for x in range(-20, 21)]:                      # -5 .. +5 degrees
        m = cv2.getRotationMatrix2D((sw / 2, sh / 2), a, 1.0)
        rows = cv2.warpAffine(ink, m, (sw, sh), flags=cv2.INTER_NEAREST).sum(axis=1, dtype=np.float64)
        score = float(np.var(rows))
        if score > best:
            best, best_a = score, a
    return best_a


def _straighten(page_bgr, angle):
    h, w = page_bgr.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(page_bgr, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))


def best_part_b(page_bgr, text_words=None):
    """Read a Part B page the most reliable way available:
      1. the PDF text layer (digital Form 16 from TRACES / payroll software: exact text, no OCR errors)
      2. for scans: OCR at normal size and at 1.5x, again after straightening a tilted page, and the
         combination of all readings (each reading tends to lose different rows).
    The reading whose own arithmetic agrees most is kept."""
    from taxsync.ocr.engine import _reading_order, ocr_image          # local import: avoid a cycle
    h, w = page_bgr.shape[:2]
    reads = []
    if text_words:
        items, regime = _collect(_reading_order([dict(x) for x in text_words]), w)
        pb = _finish(copy.deepcopy(items), regime)
        if pb["verified"]:
            pb["read_from"] = "pdf text layer"
            return pb
        reads.append(("pdf text layer", items, regime))
    def read(name, img):
        reads.append((name, *_collect(ocr_image(img), img.shape[1])))

    def best():
        tries = [(name, _finish(copy.deepcopy(items), regime)) for name, items, regime in reads]
        if len(reads) > 1:
            tries.append(("combined readings", _finish(*_merge([(items, regime) for _, items, regime in reads]))))
        return max(tries, key=lambda t: _score(t[1]))

    read("ocr", page_bgr)
    read("ocr 1.5x", _bigger(page_bgr))
    source, pb = best()
    via = [c for c in pb["checks"] if c["name"] == "Chapter VI-A adds up"]
    complete = pb["verified"] and bool(via) and via[0]["ok"] is not False
    if not complete:                                         # a tilted scan: read it again straightened
        angle = _skew_angle(cv2.cvtColor(page_bgr, cv2.COLOR_BGR2GRAY))
        if abs(angle) >= 0.25:
            straight = _straighten(page_bgr, angle)
            read("ocr straightened", straight)
            read("ocr straightened 1.5x", _bigger(straight))
            source, pb = best()
    pb["read_from"] = source
    return pb


def _bigger(img):
    return cv2.resize(img, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
