"""Step 8: run the whole pipeline on one user's documents.

Usage (from backend/):
    python scripts/run_pipeline.py                                   # demo case: same person, FY 2025-26
    python scripts/run_pipeline.py a.pdf b.pdf --80c 150000 --80d 25000
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import BASE_DIR                       # noqa: E402
from taxsync.pipeline import Pipeline             # noqa: E402
from taxsync.serialize import to_jsonable         # noqa: E402

DEMO = BASE_DIR / "tests" / "case_demo"

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    for k in ("80c", "80d", "80d_parents", "80ccd_1b", "80tta", "80e", "professional_tax"):
        ap.add_argument(f"--{k}", type=float, default=0)
    ap.add_argument("--age_band", default="below_60")
    a = ap.parse_args()
    files = [Path(f) for f in a.files] or sorted(DEMO.glob("*.pdf"))
    user = {k: getattr(a, k) for k in ("80c", "80d", "80d_parents", "80ccd_1b", "80tta", "80e", "professional_tax")
            if getattr(a, k)}                                   # only what was really typed
    user["age_band"] = a.age_band
    if not a.files:
        print("demo case: Form 16 (Part A + Part B) + 26AS + bank statement of ONE person, FY 2025-26")
        print("NO deductions typed in - they must come from Form 16 Part B automatically")

    p = Pipeline()
    print(f"models loaded in {p.load_seconds}s")
    t0 = time.time()
    res = p.process_case([(f.read_bytes(), f.name) for f in files], user)
    print(f"{len(files)} documents processed in {time.time() - t0:.1f}s\n")

    for d in res["documents"]:
        dt = d["doc_type_detail"]
        print(f"--- {d['file']}: {d['doc_type']} ({dt['source']}, {dt['confidence']:.2f}) | {d['pages']} page(s) "
              f"| {d['seconds']}s | review needed: {d['review']['needed']}")
        for fl in d["review"]["flags"]:
            print(f"      review: {fl['field']}: {fl['reason']}")
        if d["doc_type"] == "form16":
            x = d["form16"]
            print(f"      salary {x['amount_paid']} | TDS {x['tds_deducted']}")
            pb = d.get("part_b")
            if pb:
                ok = sum(1 for c in pb["checks"] if c["ok"])
                print(f"      Part B (page {[i + 1 for i in pb['pages']]}, read from {pb['read_from']}): "
                      f"{ok}/{sum(1 for c in pb['checks'] if c['ok'] is not None)} totals agree | employer regime: {pb['regime_opted']}")
        elif d["doc_type"] == "form26as":
            for dd in d["form26as"]["deductors"]:
                print(f"      {dd['name']} ({dd['tan']}) sections {dd['sections']}: paid {dd['total_paid']} TDS {dd['total_tds']}")
        elif d["doc_type"] == "bank_statement":
            b = d["bank_statement"]
            print(f"      {len(b['transactions'])} txns | savings interest {b['savings_interest']} | balance check {b['balance_check']}")

    from taxsync.tax.deductions import suggest_deductions
    sug = suggest_deductions(res["documents"], user)
    print("\n--- deductions found in the documents")
    for k, v in sug["values"].items():
        print(f"      {v['label']:42} {v['value']:>12}  [{v['status']}] {v['source']}")
    for q in sug["prompts"]:
        print("      prompt:", q)
    for q in sug["questions"]:
        print("      ask user:", q)

    print("\n--- cross-document checks")
    for c in res["cross_checks"]:
        print(f"      [{c['level']}] {c['check']}: {c['message']}")

    t = res["tax"]
    print("\n--- tax (AY 2026-27)")
    if "error" in t:
        print("     ", t["error"])
    else:
        for i in t["inputs_used"]:
            if i["amount"]:
                print(f"      {i['item']:28} {i['amount']:>14}  ({i['source']})")
        print(f"      {'':22}{'OLD':>12}{'NEW':>12}")
        for k in ("taxable_income", "total_tax", "tds_paid", "refund", "payable"):
            print(f"      {k:22}{t['old'][k]:>12,}{t['new'][k]:>12,}")
        print(f"      -> {t['recommended'].upper()} regime saves Rs. {t['savings']:,}")
        for n in t["notes"]:
            print("      note:", n)

    out = BASE_DIR / "tests" / "output" / "case_result.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(to_jsonable(res), indent=1), encoding="utf-8")
    print(f"\nfull result saved: {out}")
    print("STEP 8 DONE - send me this output")
