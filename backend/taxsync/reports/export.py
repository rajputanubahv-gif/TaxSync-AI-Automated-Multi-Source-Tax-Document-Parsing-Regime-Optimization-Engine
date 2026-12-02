"""Export what was read from the documents (and the tax comparison) as CSV or Excel.

Long format - one row per value - so every document type fits the same columns:
    Document | Type | Section | Item | Value | Confidence | Status
Cells that start with = + - @ are prefixed with ' so a spreadsheet never runs text from a document as a formula
(CSV/formula injection)."""
import csv
import io
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

COLUMNS = ["Document", "Type", "Section", "Item", "Value", "Confidence", "Status"]
TYPE = {"form16": "Form 16", "form26as": "Form 26AS", "bank_statement": "Bank statement", "other": "Other"}
TAX_ROWS = [("gross_total_income", "Gross total income"), ("deductions", "Deductions"),
            ("taxable_income", "Taxable income"), ("slab_tax", "Tax at slab rates"), ("rebate_87a", "Rebate u/s 87A"),
            ("surcharge", "Surcharge"), ("cess", "Health & education cess"), ("total_tax", "Total tax"),
            ("tds_paid", "TDS / taxes paid"), ("refund", "Refund"), ("payable", "Still to pay")]
MONEY_WORDS = ("amount", "tds", "balance", "interest", "salary", "total", "income", "paid", "debit", "credit", "value")


def _num(v):
    """'1500000.00' -> 1500000 (a real number in Excel); anything else unchanged"""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, str):
        try:
            d = Decimal(v.replace(",", "").strip())
        except InvalidOperation:
            return v
        return int(d) if d == d.to_integral_value() else float(d)
    return v


def _safe(v):
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def rows(case):
    out = []
    for d in case.get("documents") or []:
        rec, name = d.get("record") or {}, d.get("filename") or ""
        kind = TYPE.get(d.get("doc_type"), d.get("doc_type") or "")

        def add(section, item, value, conf=None, status=""):
            out.append([name, kind, section, item, value, conf, status])

        for field, f in (rec.get("fields") or {}).items():
            if not isinstance(f, dict):
                continue
            conf = f.get("conf")
            status = "check" if f.get("valid") is False else ("both models agree" if f.get("agreed") else "ok")
            value = f.get("value")
            add("Fields", field, _num(value) if any(w in field.lower() for w in MONEY_WORDS) else value,
                round(float(conf), 3) if conf not in (None, "") else None, status)
        for k, v in (rec.get("form16") or {}).items():
            if k in ("amount_paid", "tds_deducted", "tds_deposited"):
                add("Form 16 Part A totals", k.replace("_", " "), _num(v))
        for item, x in ((rec.get("part_b") or {}).get("items") or {}).items():
            if isinstance(x, dict):
                add("Form 16 Part B", item.replace("_", " "), _num(x.get("value")), None,
                    "verified" if x.get("verified") else "")
        for dd in (rec.get("form26as") or {}).get("deductors") or []:
            who = f"{dd.get('name') or 'Deductor'} ({dd.get('tan') or '-'})"
            for r in dd.get("rows") or []:
                sec = r.get("section") or "-"
                add(f"26AS: {who}", f"sec {sec} amount paid", _num(r.get("amount_paid")))
                add(f"26AS: {who}", f"sec {sec} TDS", _num(r.get("tds_deducted")))
        bank = rec.get("bank_statement") or {}
        for k in ("savings_interest", "total_credit", "total_debit", "closing_balance"):
            if k in bank:
                add("Bank statement", k.replace("_", " "), _num(bank.get(k)))
        if bank.get("transactions") is not None:
            add("Bank statement", "transactions read", len(bank["transactions"]))
    return [[_safe(c) for c in r] for r in out]


def tax_rows(case):
    tax = case.get("tax") or {}
    if not tax or tax.get("error"):
        return []
    out = [[label, _num(tax["old"].get(k)), _num(tax["new"].get(k))] for k, label in TAX_ROWS]
    out.append(["Recommended regime", "old" if tax.get("recommended") == "old" else "", "new" if tax.get("recommended") == "new" else ""])
    out.append(["Saving with the recommended regime", _num(tax.get("savings")), None])
    return out


def to_csv(case):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    w.writerows(rows(case))
    t = tax_rows(case)
    if t:
        w.writerow([])
        w.writerow(["Tax comparison (AY 2026-27)", "Old regime", "New regime"])
        w.writerows(t)
    return ("﻿" + buf.getvalue()).encode("utf-8")          # BOM: Excel opens UTF-8 (Hindi names, Rs) right


def to_xlsx(case):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    head, fill = Font(bold=True), PatternFill("solid", fgColor="F2F2F2")

    def sheet(ws, header, data, widths, money_cols=()):
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill = head, fill
        for r in data:
            ws.append(r)
        for i, wdt in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = wdt
        for col in money_cols:
            for (cell,) in ws.iter_rows(min_row=2, min_col=col, max_col=col):
                if isinstance(cell.value, (int, float)):
                    cell.number_format = "#,##0.##"
                    cell.alignment = Alignment(horizontal="right")
        ws.freeze_panes = "A2"

    ws = wb.active
    ws.title = "Extracted values"
    sheet(ws, COLUMNS, rows(case), [28, 15, 34, 30, 22, 12, 18], money_cols=(5,))
    t = tax_rows(case)
    if t:
        sheet(wb.create_sheet("Tax comparison"), ["AY 2026-27 (FY 2025-26)", "Old regime", "New regime"], t,
              [36, 18, 18], money_cols=(2, 3))
    about = wb.create_sheet("About")
    for line in (["TaxSync AI export"], ["Created", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")],
                 ["Note", "Read automatically from your documents - mistakes are possible. Not tax advice."],
                 ["Privacy", "This file contains your PAN and income. Keep it private."]):
        about.append(line)
    about.column_dimensions["A"].width, about.column_dimensions["B"].width = 14, 80
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
