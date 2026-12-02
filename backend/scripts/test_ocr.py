"""Step 2 check: run OCR on the sample documents in tests/samples and save the results.

Usage (from backend/):  python scripts/test_ocr.py
                        python scripts/test_ocr.py path\\to\\your_file.pdf
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # so "config" / "taxsync" import

from config import BASE_DIR, RASTER_DPI, TESSERACT_CMD             # noqa: E402
from taxsync.ocr.engine import ocr_pages, page_text                # noqa: E402
from taxsync.ocr.pdf import load_pages                             # noqa: E402

SAMPLES = BASE_DIR / "tests" / "samples"
OUT = BASE_DIR / "tests" / "output"
OUT.mkdir(parents=True, exist_ok=True)


def expected_values(truth: dict) -> dict:
    """a few IDs from the ground-truth file that OCR should find."""
    t = truth.get("doc_type")
    if t == "form16":
        return {"TAN": truth["tan"], "EMPLOYEE_PAN": truth["employee_pan"], "DEDUCTOR_PAN": truth["deductor_pan"]}
    if t == "form26as":
        return {"PAN": truth["pan"], "DEDUCTOR_TAN": truth["deductors"][0]["tan"]}
    if t == "bank_statement":
        return {"ACCOUNT_NO": truth["acct"]}
    return {}


def check(path: Path):
    t0 = time.time()
    pages = load_pages(path.read_bytes(), path.name)
    result = ocr_pages(pages)
    secs = time.time() - t0

    words = [w for p in result for w in p["words"]]
    conf = [w["conf"] for w in words if w["conf"] >= 0]
    text = "\n".join(page_text(p["words"])[0] for p in result)

    print(f"\n=== {path.name} ===")
    print(f"pages {len(pages)} | size {pages[0].shape[1]}x{pages[0].shape[0]} | words {len(words)} "
          f"| mean conf {sum(conf) / max(1, len(conf)):.1f} | {secs:.1f}s")
    print("first lines:")
    for line in text.splitlines()[:6]:
        print("   ", line[:100])

    found_all = True
    truth_file = SAMPLES / (path.stem.replace("_scan", "") + "_truth.json")
    if truth_file.exists():
        compact = text.replace(" ", "")
        for k, v in expected_values(json.loads(truth_file.read_text(encoding="utf-8"))).items():
            hit = str(v) in compact
            found_all &= hit
            print(f"    {k:13} {v:16} {'FOUND' if hit else 'not found'}")

    (OUT / f"{path.stem}_ocr.json").write_text(json.dumps(result), encoding="utf-8")
    (OUT / f"{path.stem}_ocr.txt").write_text(text, encoding="utf-8")
    return found_all


if __name__ == "__main__":
    print("tesseract:", TESSERACT_CMD, "| dpi:", RASTER_DPI)
    files = [Path(a) for a in sys.argv[1:]] or sorted(p for p in SAMPLES.iterdir()
                                                       if p.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png"})
    ok = all([check(f) for f in files])
    print(f"\nOCR output saved in {OUT}")
    print("STEP 2 PASSED" if ok else "STEP 2: some IDs not found (see above) - send me this output")
