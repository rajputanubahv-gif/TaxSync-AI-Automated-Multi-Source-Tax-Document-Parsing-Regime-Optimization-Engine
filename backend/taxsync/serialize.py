"""JSON <-> Python for records: Decimal and date become strings in JSON and come back as Decimal / date."""
from datetime import date
from decimal import Decimal, InvalidOperation

MONEY_KEYS = {"amount_paid", "tds_deducted", "tds_deposited", "total_tds", "total_paid", "total_deposited",
              "printed_total_paid", "printed_total_tds", "challan_total", "salary_tds", "interest_income",
              "amount", "balance", "total_debit", "total_credit", "closing_balance", "savings_interest"}
MONEY_FIELDS = {"AMOUNT_PAID", "TDS_DEDUCTED", "TDS_DEPOSITED", "OPENING_BALANCE", "TOTAL_TAX"}
DATE_KEYS = {"txn_date", "booking_date", "deposit_date"}
DATE_FIELDS = {"PERIOD_FROM", "PERIOD_TO", "STMT_FROM", "STMT_TO"}


def to_jsonable(obj):
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, date):
        return obj.isoformat()
    return obj


def _dec(v):
    try:
        return Decimal(str(v)) if v not in (None, "") else None
    except InvalidOperation:
        return None


def _date(v):
    try:
        return date.fromisoformat(v) if isinstance(v, str) else v
    except ValueError:
        return None


def _part_b(pb):
    """Part B amounts come back from the database as strings -> Decimal again"""
    pb = dict(pb)
    pb["items"] = {k: {**it, "value": _dec(it.get("value")),
                       "candidates": [_dec(c) for c in it.get("candidates") or []]}
                   for k, it in (pb.get("items") or {}).items()}
    return pb


def from_jsonable(obj, key=None):
    """record JSON (e.g. sent back by the Review page) -> record with Decimals / dates"""
    if key == "part_b" and isinstance(obj, dict):
        return _part_b(obj)
    if isinstance(obj, dict):
        if "value" in obj and key in MONEY_FIELDS:
            return {**obj, "value": _dec(obj["value"])}
        if "value" in obj and key in DATE_FIELDS:
            return {**obj, "value": _date(obj["value"])}
        return {k: from_jsonable(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [from_jsonable(v) for v in obj]
    if key in MONEY_KEYS and isinstance(obj, (str, int, float)):
        return _dec(obj)
    if key in DATE_KEYS and isinstance(obj, str):
        return _date(obj)
    return obj
