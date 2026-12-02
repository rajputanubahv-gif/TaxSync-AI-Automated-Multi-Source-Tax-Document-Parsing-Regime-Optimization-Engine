"""Step 7 check: (1) known tax cases with pytest, (2) tax on the records saved by Step 6.

Usage (from backend/):  python scripts/test_tax.py
"""
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import BASE_DIR                         # noqa: E402
from taxsync.tax.itg_adapter import compute_tax     # noqa: E402

OUT = BASE_DIR / "tests" / "output"
MONEY_KEYS = {"amount_paid", "tds_deducted", "tds_deposited", "total_tds", "savings_interest", "interest_income"}


def load_record(path):
    """JSON (strings) -> Decimals where the tax adapter needs numbers"""
    def fix(o, key=None):
        if isinstance(o, dict):
            return {k: fix(v, k) for k, v in o.items()}
        if isinstance(o, list):
            return [fix(v) for v in o]
        if key in MONEY_KEYS and isinstance(o, str):
            return Decimal(o)
        return o
    return fix(json.loads(path.read_text(encoding="utf-8")))


def show(r):
    if "error" in r:
        print("   ", r["error"])
        return
    print("   inputs used:")
    for i in r["inputs_used"]:
        if i["amount"]:
            print(f"      {i['item']:28} {i['amount']:>14}   ({i['source']})")
    print(f"   {'':22}{'OLD':>14}{'NEW':>14}")
    for k in ("gross_total_income", "deductions", "taxable_income", "slab_tax", "rebate_87a", "surcharge", "cess",
              "total_tax", "tds_paid", "refund", "payable"):
        print(f"   {k:22}{r['old'][k]:>14,}{r['new'][k]:>14,}")
    print(f"   recommended: {r['recommended'].upper()} regime, saves Rs. {r['savings']:,}")
    for n in r["notes"]:
        print("   note:", n)


if __name__ == "__main__":
    print("=== 1) known cases (pytest) ===")
    res = subprocess.run([sys.executable, "-m", "pytest", str(BASE_DIR / "tests" / "test_tax.py"), "-q"],
                         cwd=BASE_DIR)
    print("\n=== 2) Form 26AS sample record from Step 6 (AY 2026-27) ===")
    rec_file = OUT / "sample_form26as_record.json"
    if rec_file.exists():
        show(compute_tax([load_record(rec_file)], {"80c": 150000, "80d": 25000}))
    else:
        print("   run scripts/test_validation.py first")
    print("\nSTEP 7 PASSED" if res.returncode == 0 else "\nSTEP 7: send me this output")
