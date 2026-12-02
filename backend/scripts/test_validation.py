"""Step 6 check: full chain on the samples
OCR -> CNN + keywords -> LayoutLMv3 + spaCy -> merge -> structured + validated record -> cross-document checks.

Usage (from backend/):  python scripts/test_validation.py
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import BASE_DIR                                    # noqa: E402
from taxsync.extraction.fields import build_record, to_jsonable  # noqa: E402
from taxsync.extraction.merge import merge_spans               # noqa: E402
from taxsync.ml.classifier import DocClassifier                # noqa: E402
from taxsync.ml.doc_type import decide                         # noqa: E402
from taxsync.ml.layout_extractor import LayoutExtractor        # noqa: E402
from taxsync.ml.ner_extractor import NerExtractor              # noqa: E402
from taxsync.ocr.engine import ocr_image, page_text            # noqa: E402
from taxsync.ocr.pdf import load_pages                         # noqa: E402
from taxsync.validation.cross_checks import cross_check        # noqa: E402

SAMPLES = BASE_DIR / "tests" / "samples"
OUT = BASE_DIR / "tests" / "output"
OUT.mkdir(parents=True, exist_ok=True)


def show_value(v):
    return "-" if v is None else str(v)


def compare(rec, truth):
    """a few key numbers vs the truth file -> list of (name, got, want, ok)"""
    t = truth["doc_type"]
    f = rec["fields"]
    g = lambda k: (f.get(k) or {}).get("value")
    rows = []
    if t == "form16":
        x = rec["form16"]
        rows = [("TAN", g("TAN"), truth["tan"]), ("EMPLOYEE_PAN", g("EMPLOYEE_PAN"), truth["employee_pan"]),
                ("amount_paid", x["amount_paid"], truth["total_paid"]),
                ("tds_deducted", x["tds_deducted"], truth["total_ded"]),
                ("tds_deposited", x["tds_deposited"], truth["total_dep"])]
    elif t == "form26as":
        rows = [("PAN", g("PAN"), truth["pan"]),
                ("deductors", len(rec["form26as"]["deductors"]), len(truth["deductors"]))]
    elif t == "bank_statement":
        b = rec["bank_statement"]
        rows = [("ACCOUNT_NO", g("ACCOUNT_NO"), truth["acct"]),
                ("opening_balance", g("OPENING_BALANCE"), truth["opening"])]
        n = len(b["transactions"])
        tx = truth["txns"][:n]
        rows.append(("debit/credit right", sum(a["kind"] == ("debit" if t_["kind"] == "dr" else "credit")
                                               for a, t_ in zip(b["transactions"], tx)), n))
    out = []
    for name, got, want in rows:
        try:
            ok = float(got) == float(want)
        except (TypeError, ValueError):
            ok = str(got) == str(want)
        out.append((name, got, want, ok))
    return out


if __name__ == "__main__":
    t0 = time.time()
    clf, lay, ner = DocClassifier(), LayoutExtractor(), NerExtractor()
    print(f"models loaded in {time.time() - t0:.1f}s")

    records, hits, total = [], 0, 0
    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in {".pdf", ".jpg"})
    for f in files:
        t1 = time.time()
        page = load_pages(f.read_bytes(), f.name, max_pages=1)[0]
        words = ocr_image(page)
        dt = decide(clf.classify(page), page_text(words)[0])
        spans = merge_spans(lay.extract(page, words), ner.extract(words)) if dt["doc_type"] != "other" else []
        rec = build_record(dt["doc_type"], spans)
        rec["file"], rec["doc_type_detail"] = f.name, dt
        records.append(rec)
        (OUT / f"{f.stem}_record.json").write_text(json.dumps(to_jsonable(rec), indent=1), encoding="utf-8")

        print(f"\n=== {f.name} -> {rec['doc_type']} ({dt['source']}, {dt['confidence']:.2f})  {time.time() - t1:.1f}s")
        for k, v in rec["fields"].items():
            flag = "" if v["valid"] else "  <-- check"
            print(f"   {k:16} {show_value(v['value']):32} conf={v['conf'] if v['conf'] is not None else '-'}"
                  f" {v['source']}{' agreed' if v.get('agreed') else ''}{flag}")
        if rec["doc_type"] == "form16":
            x = rec["form16"]
            print(f"   paid {x['amount_paid']} | TDS deducted {x['tds_deducted']} | deposited {x['tds_deposited']}"
                  f" | challans {len(x['challans'])}")
        elif rec["doc_type"] == "form26as":
            for d in rec["form26as"]["deductors"]:
                print(f"   deductor {d['name']} ({d['tan']}): {len(d['rows'])} rows, paid {d['total_paid']}, TDS {d['total_tds']}")
        elif rec["doc_type"] == "bank_statement":
            b = rec["bank_statement"]
            print(f"   {len(b['transactions'])} txns | debit {b['total_debit']} | credit {b['total_credit']}"
                  f" | closing {b['closing_balance']} | balance check {b['balance_check']}")
        for i in rec["issues"]:
            print(f"   [{i['level']}] {i['field']}: {i['message']}")

        truth = SAMPLES / (f.stem.replace("_scan", "") + "_truth.json")
        if truth.exists():
            for name, got, want, ok in compare(rec, json.loads(truth.read_text(encoding="utf-8"))):
                hits += ok
                total += 1
                print(f"   check {name:20} {'OK' if ok else 'WRONG':6} got={got} want={want}")

    print("\n=== cross-document checks (samples are DIFFERENT people, so PAN/name warnings are expected) ===")
    for i in cross_check([r for r in records if r["file"] != "sample_form16_scan.jpg"]):
        print(f"   [{i['level']}] {i['check']}: {i['message']}")

    print(f"\nkey numbers correct: {hits}/{total}")
    print(f"records saved in {OUT}")
    print("STEP 6 PASSED" if total and hits == total else "STEP 6: send me this output")
