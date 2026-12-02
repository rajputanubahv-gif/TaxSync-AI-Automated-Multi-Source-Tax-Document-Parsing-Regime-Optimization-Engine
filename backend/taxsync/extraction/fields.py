"""Merged spans -> one structured, validated record per document.

Every single-value field comes out as
    {"value": cleaned value, "raw": OCR text, "conf": model confidence, "source": layoutlmv3/spacy,
     "valid": format/logic check passed, "agreed": both models found the same text}
Problems are collected in record["issues"] as {"level": "error"|"warning"|"info", "field", "message"},
so the Review page can show them to the user.
"""
from collections import defaultdict
from decimal import Decimal

from taxsync.validation.amounts import amount, parse_amount
from taxsync.validation.dates import ay_to_fy, fy_bounds, fy_to_ay, parse_date, parse_year_range
from taxsync.validation.ids import PAN_RE, TAN_RE, clean_id

D0 = Decimal("0")
TOL = Decimal("1.00")                     # rupee tolerance for totals

SINGLE = {
    "form16": ["EMPLOYER_NAME", "EMPLOYEE_NAME", "DEDUCTOR_PAN", "EMPLOYEE_PAN", "TAN", "CERT_NO",
               "ASSESSMENT_YEAR", "PERIOD_FROM", "PERIOD_TO"],
    "form26as": ["PAN", "ASSESSEE_NAME", "FINANCIAL_YEAR", "ASSESSMENT_YEAR"],
    "bank_statement": ["ACCOUNT_NAME", "ACCOUNT_NO", "BRANCH", "STMT_FROM", "STMT_TO", "OPENING_BALANCE"],
}
ID_FIELDS = {"DEDUCTOR_PAN": "PAN", "EMPLOYEE_PAN": "PAN", "PAN": "PAN", "TAN": "TAN"}
DATE_FIELDS = {"PERIOD_FROM", "PERIOD_TO", "STMT_FROM", "STMT_TO", "TXN_DATE", "BOOKING_DATE", "DEPOSIT_DATE"}
YEAR_FIELDS = {"ASSESSMENT_YEAR", "FINANCIAL_YEAR"}
MONEY_FIELDS = {"AMOUNT_PAID", "TDS_DEDUCTED", "TDS_DEPOSITED", "OPENING_BALANCE", "TOTAL_TAX",
                "DEBIT", "CREDIT", "BALANCE"}


# ====================================================================== helpers
def _issue(rec, level, field, message):
    rec["issues"].append({"level": level, "field": field, "message": message})


def clean_value(field, text):
    """-> (value, valid)"""
    if field in ID_FIELDS:
        return clean_id(text, ID_FIELDS[field])
    if field in DATE_FIELDS:
        d = parse_date(text)
        return (d, d is not None)
    if field in YEAR_FIELDS:
        y = parse_year_range(text)
        return (y, y is not None)
    if field in MONEY_FIELDS:
        a = amount(text)
        return (a, a is not None)
    if field == "ACCOUNT_NO":
        digits = "".join(ch for ch in text if ch.isdigit())
        return digits, 9 <= len(digits) <= 18
    if field == "CERT_NO":
        v = "".join(ch for ch in text.upper() if ch.isalnum())
        return v, len(v) >= 5
    v = " ".join(str(text).split()).strip(" :-|,.")
    return v, len(v) >= 2


KNOWN_SECTIONS = {"192", "192A", "193", "194", "194A", "194B", "194BB", "194C", "194D", "194DA", "194E", "194EE",
                  "194G", "194H", "194I", "194IA", "194IB", "194IC", "194J", "194K", "194LA", "194LB", "194LBA",
                  "194LBB", "194LBC", "194M", "194N", "194O", "194P", "194Q", "194R", "194S", "195", "196A",
                  "196B", "196C", "196D", "206CQ"}


def normalize_section(text):
    """'194a' -> '194A', '192.' -> '192', '1940' -> '194O' (OCR reads the letter O as zero)"""
    if not text:
        return None
    v = "".join(ch for ch in str(text).upper() if ch.isalnum())
    if v.startswith("SEC"):
        v = v[3:]
    if v in KNOWN_SECTIONS:
        return v
    fixed = v[:3] + v[3:].replace("0", "O").replace("1", "I").replace("4", "A").replace("8", "B")
    return fixed if fixed in KNOWN_SECTIONS else (v or None)


def _score(s, valid):
    return (1 if valid else 0, (s.get("conf") if s.get("conf") is not None else 0.5) + (0.1 if s.get("agreed") else 0))


def pick_single(spans, field):
    best = None
    for s in spans:
        if s["field"] != field:
            continue
        val, ok = clean_value(field, s["text"])
        cand = {"value": val, "raw": s["text"], "conf": s.get("conf"), "source": s.get("source"),
                "valid": ok, "agreed": s.get("agreed", False), "page": s["page"], "box": s["box"]}
        if best is None or _score(s, ok) > _score(best["_span"], best["valid"]):
            best = {**cand, "_span": s}
    if best:
        best.pop("_span")
    return best


def fix_swapped_ids(spans):
    """spaCy sometimes swaps TAN and PAN: a 'TAN' span whose text is clearly a PAN (and vice versa) is relabelled."""
    out = []
    for s in spans:
        f = s["field"]
        if f in ID_FIELDS:
            want = ID_FIELDS[f]
            raw = "".join(ch for ch in s["text"].upper() if ch.isalnum())
            other = "TAN" if want == "PAN" else "PAN"
            strict_other = bool((TAN_RE if other == "TAN" else PAN_RE).match(raw))
            if strict_other and not clean_id(s["text"], want)[1]:
                if f == "TAN":
                    s = {**s, "field": "DEDUCTOR_PAN", "relabelled_from": "TAN"}
                elif f in ("DEDUCTOR_PAN", "PAN"):
                    s = {**s, "field": "TAN", "relabelled_from": f}
        out.append(s)
    return out


def total_of(values):
    """Quarter / row values plus (maybe) a printed total -> the total.
    Looks for a value T such that the other values (<= T) add up to T (rows + total row) or 2T
    (rows + total + challans/duplicate total). Values above T are OCR outliers and ignored.
    If no such T exists, the values are plain rows -> their sum."""
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    for t in sorted(set(vals), reverse=True):
        others = list(vals)
        others.remove(t)
        rest = sum(v for v in others if v <= t)
        if abs(rest - t) <= TOL or abs(rest - 2 * t) <= TOL or all(abs(v - t) <= TOL for v in others):
            return t
    return sum(vals)


def _lines(spans):
    rows = defaultdict(list)
    for s in spans:
        rows[(s["page"], tuple(s["line"]))].append(s)
    return [rows[k] for k in sorted(rows, key=lambda k: (k[0], min(x["box"][1] for x in rows[k])))]


def _ser(v):
    if isinstance(v, Decimal):
        return str(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def to_jsonable(obj):
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    return _ser(obj)


# ====================================================================== Form 16
def build_form16(spans, rec):
    f = rec["fields"]
    paid_vals = [amount(s["text"]) for s in spans if s["field"] == "AMOUNT_PAID"]
    total_paid = total_of(paid_vals)

    ded_vals = [amount(s["text"]) for s in spans if s["field"] == "TDS_DEDUCTED"]
    if total_paid:
        dropped = [v for v in ded_vals if v is not None and v >= total_paid]
        if dropped:
            _issue(rec, "info", "TDS_DEDUCTED", f"ignored {len(dropped)} value(s) >= amount paid (mislabelled)")
        ded_vals = [v for v in ded_vals if v is not None and v < total_paid]
    total_ded = total_of(ded_vals)

    challans, dep_vals = [], []
    for row in _lines(spans):
        fields = {s["field"] for s in row}
        if fields & {"BSR_CODE", "CHALLAN_SERIAL", "DEPOSIT_DATE"}:
            c = {"bsr_code": None, "deposit_date": None, "challan_serial": None, "amount": None}
            for s in row:
                if s["field"] == "BSR_CODE":
                    c["bsr_code"] = "".join(ch for ch in s["text"] if ch.isdigit()) or None
                elif s["field"] == "DEPOSIT_DATE":
                    c["deposit_date"] = parse_date(s["text"])
                elif s["field"] == "CHALLAN_SERIAL":
                    c["challan_serial"] = "".join(ch for ch in s["text"] if ch.isdigit()) or None
                elif s["field"] == "TDS_DEPOSITED":
                    c["amount"] = amount(s["text"])
            challans.append(c)
        else:
            dep_vals += [amount(s["text"]) for s in row if s["field"] == "TDS_DEPOSITED"]
    total_dep = total_of(dep_vals)
    if total_ded is not None and total_dep is not None and abs(total_dep - total_ded) > TOL \
            and any(v is not None and abs(v - total_ded) <= TOL for v in dep_vals):
        total_dep = total_ded                                   # a printed total equal to TDS deducted exists
    challan_total = sum((c["amount"] for c in challans if c["amount"] is not None), D0) if challans else None

    rec["form16"] = {"amount_paid": total_paid, "tds_deducted": total_ded, "tds_deposited": total_dep,
                     "challans": challans, "challan_total": challan_total}

    # ---- checks
    if total_paid is None:
        _issue(rec, "error", "AMOUNT_PAID", "amount paid/credited not found")
    if total_ded is None:
        _issue(rec, "error", "TDS_DEDUCTED", "tax deducted not found")
    if total_ded is not None and total_dep is not None and abs(total_ded - total_dep) > TOL:
        _issue(rec, "warning", "TDS_DEPOSITED", f"TDS deducted {total_ded} != TDS deposited {total_dep}")
    if challan_total and total_dep and abs(challan_total - total_dep) > TOL:
        _issue(rec, "info", "CHALLAN", f"challan amounts add up to {challan_total}, total deposited {total_dep}")
    ay = (f.get("ASSESSMENT_YEAR") or {}).get("value")
    pf, pt = (f.get("PERIOD_FROM") or {}).get("value"), (f.get("PERIOD_TO") or {}).get("value")
    if ay:
        lo, hi = fy_bounds(ay_to_fy(ay))
        for key, d in (("PERIOD_FROM", pf), ("PERIOD_TO", pt)):
            if d and not lo <= d <= hi:
                _issue(rec, "warning", key, f"{d} is outside FY {ay_to_fy(ay)} (AY {ay})")
                f[key]["valid"] = False
    if pf and pt and pf > pt:
        _issue(rec, "warning", "PERIOD_TO", "period 'to' is before period 'from'")
    emp = (f.get("EMPLOYEE_PAN") or {}).get("value")
    if emp and len(emp) == 10 and emp[3] != "P":
        _issue(rec, "warning", "EMPLOYEE_PAN", f"4th letter of an individual's PAN should be 'P', got '{emp[3]}'")


# ====================================================================== Form 26AS
def _cy(s):
    return (s["box"][1] + s["box"][3]) / 2


def _median_gap(ys):
    gaps = sorted(b - a for a, b in zip(ys, ys[1:]) if b - a > 0)
    return gaps[len(gaps) // 2] if gaps else 40


def build_26as(spans, rec):
    """Rows are rebuilt from geometry, not from OCR lines (one printed row is often 2-3 OCR lines):
    every TXN_DATE is a row anchor; SECTION / BOOKING_DATE / amounts join the nearest anchor on the same page.
    DEDUCTOR_NAME / TAN spans form deductor headers; amounts closer to a header than to any row are its totals."""
    deductors = []
    pages = sorted({s["page"] for s in spans})
    for pg in pages:
        ps = [s for s in spans if s["page"] == pg]
        anchors = sorted((s for s in ps if s["field"] == "TXN_DATE"), key=_cy) or \
            sorted((s for s in ps if s["field"] == "BOOKING_DATE"), key=_cy)
        anchor_field = anchors[0]["field"] if anchors else None
        heads = []
        gap = _median_gap([_cy(a) for a in anchors])
        for s in sorted((s for s in ps if s["field"] in ("DEDUCTOR_NAME", "TAN")), key=_cy):
            h = heads[-1] if heads else None
            if h and s["field"] not in h and abs(_cy(s) - h["y"]) < 1.5 * gap:
                h[s["field"]] = s["text"]                       # name and TAN of the same deductor
            else:
                heads.append({"y": _cy(s), s["field"]: s["text"], "totals": {}})
        gap = _median_gap([_cy(a) for a in anchors])
        rows = [{"_y": _cy(a), "_d": {}, "anchor": a} for a in anchors]

        for s in ps:
            if s["field"] not in ("SECTION", "BOOKING_DATE", "AMOUNT_PAID", "TDS_DEDUCTED", "TDS_DEPOSITED") \
                    or s["field"] == anchor_field:
                continue
            y = _cy(s)
            r = min(rows, key=lambda r: abs(r["_y"] - y)) if rows else None
            da = abs(r["_y"] - y) if r else 1e9
            h = min(heads, key=lambda h: abs(h["y"] - y)) if heads else None
            dh = abs(h["y"] - y) if h else 1e9
            if h and dh < da and s["field"] != "SECTION":
                h["totals"].setdefault(s["field"], s["text"])
                continue
            if r and da <= 1.0 * gap and (s["field"] not in r["_d"] or da < r["_d"][s["field"]][1]):
                r["_d"][s["field"]] = (s["text"], da)

        for r in rows:
            h = None
            for cand in heads:
                if cand["y"] <= r["_y"] + 0.5 * gap:
                    h = cand
            name = h.get("DEDUCTOR_NAME") if h else None
            tan = clean_id(h["TAN"], "TAN")[0] if h and h.get("TAN") else None
            d = next((x for x in deductors if (name and x["name"] == name) or (tan and x["tan"] == tan)
                      or (h is not None and x.get("_h") is h)), None)
            if d is None:
                d = {"name": name, "tan": tan, "rows": [], "_h": h,
                     "printed_total_paid": amount(h["totals"].get("AMOUNT_PAID")) if h else None,
                     "printed_total_tds": amount(h["totals"].get("TDS_DEDUCTED")) if h else None}
                deductors.append(d)
            g = lambda k: r["_d"].get(k, (None,))[0]
            a = r["anchor"]
            d["rows"].append({
                "section": normalize_section(g("SECTION")),
                "txn_date": parse_date(a["text"]) if anchor_field == "TXN_DATE" else None,
                "booking_date": parse_date(a["text"]) if anchor_field == "BOOKING_DATE" else parse_date(g("BOOKING_DATE")),
                "amount_paid": amount(g("AMOUNT_PAID")),
                "tds_deducted": amount(g("TDS_DEDUCTED")),
                "tds_deposited": amount(g("TDS_DEPOSITED")),
            })
    for d in deductors:
        d.pop("_h", None)

    for d in deductors:
        d["total_paid"] = sum((r["amount_paid"] for r in d["rows"] if r["amount_paid"] is not None), D0)
        d["total_tds"] = sum((r["tds_deducted"] for r in d["rows"] if r["tds_deducted"] is not None), D0)
        d["total_deposited"] = sum((r["tds_deposited"] for r in d["rows"] if r["tds_deposited"] is not None), D0)
        secs = {r["section"] for r in d["rows"] if r["section"]}
        d["sections"] = sorted(secs)
        for r in d["rows"]:
            if r["amount_paid"] is not None and r["tds_deducted"] is not None and r["tds_deducted"] > r["amount_paid"]:
                _issue(rec, "warning", "TDS_DEDUCTED", f"{d['name']}: TDS {r['tds_deducted']} > amount {r['amount_paid']}")
        if d["printed_total_tds"] is not None and d["rows"] and abs(d["printed_total_tds"] - d["total_tds"]) > TOL:
            _issue(rec, "info", "TDS_DEDUCTED",
                   f"{d['name'] or d['tan']}: rows add up to {d['total_tds']}, printed total {d['printed_total_tds']}")
        if d["tan"] and not clean_id(d["tan"], "TAN")[1]:
            _issue(rec, "warning", "TAN", f"deductor TAN '{d['tan']}' has an invalid format")

    total_tds = sum((d["total_tds"] for d in deductors), D0)
    rec["form26as"] = {"deductors": deductors, "total_tds": total_tds,
                       "salary_tds": sum((r["tds_deducted"] or D0 for d in deductors for r in d["rows"]
                                          if (r["section"] or "").startswith("192")), D0),
                       "interest_income": sum((r["amount_paid"] or D0 for d in deductors for r in d["rows"]
                                               if (r["section"] or "").upper().startswith("194A")), D0)}
    f = rec["fields"]
    fy = (f.get("FINANCIAL_YEAR") or {}).get("value")
    if fy and not f.get("ASSESSMENT_YEAR"):
        f["ASSESSMENT_YEAR"] = {"value": fy_to_ay(fy), "raw": None, "conf": None, "source": "derived from FY",
                                "valid": True, "agreed": False}
    if not deductors:
        _issue(rec, "error", "DEDUCTOR_NAME", "no TDS entries found")


# ====================================================================== bank statement
def build_bank(spans, rec):
    """Every BALANCE is a transaction anchor. DEBIT/CREDIT join the nearest balance on the same page
    (an amount with no balance nearby becomes its own transaction). A DESCRIPTION belongs to the nearest
    transaction at or above it (wrapped descriptions and 'amount line + description line' layouts).
    Then the balance arithmetic (previous balance +/- amount = balance) decides debit vs credit and
    repairs amounts that OCR misread or the model missed."""
    txns = []
    for pg in sorted({s["page"] for s in spans}):
        ps = [s for s in spans if s["page"] == pg]
        bals = sorted((s for s in ps if s["field"] == "BALANCE"), key=_cy)
        gap = _median_gap([_cy(b) for b in bals])
        page_tx = [{"page": pg, "y": s["box"][1], "cy": _cy(s), "balance": amount(s["text"]), "amount": None,
                    "kind": None, "sign": None, "_d": None, "description": []} for s in bals]
        for s in sorted((s for s in ps if s["field"] in ("DEBIT", "CREDIT")), key=_cy):
            val, neg = parse_amount(s["text"])
            cy = _cy(s)
            t = min(page_tx, key=lambda t: abs(t["cy"] - cy)) if page_tx else None
            d = abs(t["cy"] - cy) if t else 1e9
            if t is None or d > 0.6 * gap or (t["_d"] is not None and t["_d"] <= d):
                t = {"page": pg, "y": s["box"][1], "cy": cy, "balance": None, "amount": None, "kind": None,
                     "sign": None, "_d": None, "description": []}
                page_tx.append(t)
                d = 0
            t.update(amount=val, kind="debit" if s["field"] == "DEBIT" else "credit",
                     sign="-" if neg else None, _d=d, y=min(t["y"], s["box"][1]))
        page_tx.sort(key=lambda t: t["cy"])
        for s in ps:
            if s["field"] != "DESCRIPTION" or not page_tx:
                continue
            cy = _cy(s)
            above = [t for t in page_tx if t["y"] <= cy]
            target = max(above, key=lambda t: t["y"]) if above else page_tx[0]
            target["description"].append((s["box"][1], s["box"][0], s["text"]))
        txns += page_tx

    out = []
    for t in txns:
        desc = " ".join(x[2] for x in sorted(t["description"])) or None
        out.append({"description": desc, "amount": t["amount"],
                    "kind": "debit" if t["sign"] == "-" else t["kind"], "balance": t["balance"],
                    "kind_source": "sign" if t["sign"] == "-" else ("model" if t["kind"] else None)})
    txns = out

    # ---- balance arithmetic
    f = rec["fields"]
    opening = (f.get("OPENING_BALANCE") or {}).get("value")
    bal = [opening] + [t["balance"] for t in txns]          # bal[i] = balance before txns[i] ... (index shift)

    def step_ok(i):                                         # does txns[i] connect bal[i] -> bal[i+1]?
        p, b, a = bal[i], bal[i + 1], txns[i]["amount"]
        return p is not None and b is not None and a is not None and abs(abs(b - p) - a) <= TOL

    ok_steps = [step_ok(i) for i in range(len(txns))]
    trusted = [False] * len(bal)
    for i, ok in enumerate(ok_steps):
        if ok:
            trusted[i] = trusted[i + 1] = True
    checked = ok = repaired = 0
    for i, t in enumerate(txns):
        p, b = bal[i], bal[i + 1]
        if p is None or b is None:
            continue
        delta = b - p
        checked += 1
        if ok_steps[i]:
            ok += 1
            kind = "credit" if delta > 0 else "debit"
            if kind != t["kind"]:
                t["kind"] = kind
            t["kind_source"] = "balance"
        elif trusted[i] and trusted[i + 1] or t["amount"] is None:
            if abs(delta) > 0:
                old = t["amount"]
                t["amount"], t["kind"], t["kind_source"] = abs(delta), ("credit" if delta > 0 else "debit"), "balance"
                t["repaired_from"] = str(old) if old is not None else None
                repaired += 1

    if opening is None and txns and txns[0]["balance"] is not None and txns[0]["amount"] is not None \
            and txns[0]["kind"]:
        first = txns[0]
        derived = first["balance"] + first["amount"] if first["kind"] == "debit" else first["balance"] - first["amount"]
        f["OPENING_BALANCE"] = {"value": derived, "raw": None, "conf": None,
                                "source": "derived from first transaction", "valid": True, "agreed": False}
        _issue(rec, "info", "OPENING_BALANCE", f"not printed - derived from first transaction: {derived}")

    interest = [t for t in txns if t["kind"] == "credit" and t["description"]
                and any(k in t["description"].upper().replace(" ", "")
                        for k in ("INT.PD", "INTEREST", "INTPD", "SBINT", "INTCR", "INT.CR"))]
    rec["bank_statement"] = {
        "transactions": txns,
        "total_debit": sum((t["amount"] for t in txns if t["kind"] == "debit" and t["amount"]), D0),
        "total_credit": sum((t["amount"] for t in txns if t["kind"] == "credit" and t["amount"]), D0),
        "closing_balance": next((t["balance"] for t in reversed(txns) if t["balance"] is not None), None),
        "savings_interest": sum((t["amount"] for t in interest), D0),
        "balance_check": {"checked": checked, "ok": ok, "repaired": repaired},
    }
    if repaired:
        _issue(rec, "info", "DEBIT", f"{repaired} amount(s) filled in / corrected from the running balance")
    if checked and ok + repaired < checked:
        _issue(rec, "warning", "BALANCE", f"balance arithmetic matches for {ok + repaired}/{checked} transactions")
    if not txns:
        _issue(rec, "error", "BALANCE", "no transactions found")


# ====================================================================== entry point
def build_record(doc_type, spans, part_b=None):
    rec = {"doc_type": doc_type, "fields": {}, "issues": []}
    if part_b:
        rec["part_b"] = part_b
    if doc_type not in SINGLE:
        return rec
    spans = fix_swapped_ids(spans)
    for field in SINGLE[doc_type]:
        v = pick_single(spans, field)
        if v is not None:
            rec["fields"][field] = v
            if not v["valid"]:
                _issue(rec, "warning", field, f"'{v['raw']}' does not look like a valid {field}")
        elif field not in {"BRANCH", "OPENING_BALANCE", "ASSESSMENT_YEAR", "CERT_NO"}:
            _issue(rec, "warning", field, f"{field} not found")
    {"form16": build_form16, "form26as": build_26as, "bank_statement": build_bank}[doc_type](spans, rec)
    if doc_type == "form16" and part_b:
        _attach_part_b(rec, part_b, has_part_a=bool(spans))
    return rec


def _attach_part_b(rec, pb, has_part_a):
    """Part B present: fill / cross-check the Part A numbers, report which arithmetic checks failed."""
    items = pb.get("items", {})
    x = rec["form16"]
    gross = items.get("gross_total") or items.get("salary_current")
    if not has_part_a:                                         # only Part B uploaded
        rec["issues"] = [i for i in rec["issues"] if i["field"] not in SINGLE["form16"] + ["AMOUNT_PAID",
                                                                                           "TDS_DEDUCTED"]]
        if gross:
            x["amount_paid"], x["paid_source"] = gross["value"], "Form 16 Part B"
        _issue(rec, "info", "PART_B", "only Part B found - upload Part A too for TAN, PAN and TDS")
    elif gross and x.get("amount_paid") is not None and abs(gross["value"] - x["amount_paid"]) > TOL:
        _issue(rec, "warning", "AMOUNT_PAID", f"Part A amount paid {x['amount_paid']} vs Part B gross salary "
                                              f"{gross['value']}")
    for c in pb.get("checks", []):
        if c["ok"] is False:
            _issue(rec, "warning", "PART_B", f"Part B check failed: {c['name']} ({c.get('detail', '')})")
    if pb.get("verified"):
        _issue(rec, "info", "PART_B", f"Part B read from {pb.get('read_from')}: all {sum(1 for c in pb['checks'] if c['ok'])} totals agree")
