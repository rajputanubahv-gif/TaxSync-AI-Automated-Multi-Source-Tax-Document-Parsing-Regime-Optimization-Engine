"""Step 4 check: LayoutLMv3 field extraction on the sample documents.

Usage (from backend/):  python scripts/test_layoutlm.py
                        python scripts/test_layoutlm.py path\\to\\your_file.pdf
"""
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _truth import check                                  # noqa: E402

from config import BASE_DIR                               # noqa: E402
from taxsync.ml.layout_extractor import LayoutExtractor   # noqa: E402
from taxsync.ocr.engine import ocr_image, page_text                  # noqa: E402
from taxsync.ocr.pdf import load_pages                    # noqa: E402

SAMPLES = BASE_DIR / "tests" / "samples"


if __name__ == "__main__":
    t0 = time.time()
    ext = LayoutExtractor()
    print(f"LayoutLMv3 loaded in {time.time() - t0:.1f}s | {len(ext.id2label)} labels | device {ext.device}")

    files = [Path(a) for a in sys.argv[1:]] or sorted(p for p in SAMPLES.iterdir()
                                                       if p.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png"}
                                                       and "other" not in p.name)
    hits = total = 0
    for f in files:
        page = load_pages(f.read_bytes(), f.name, max_pages=1)[0]
        words = ocr_image(page)
        t1 = time.time()
        spans = ext.extract(page, words)
        by_field = defaultdict(list)
        for s in spans:
            by_field[s["field"]].append(s)
        print(f"\n=== {f.name} === {len(words)} words, {len(spans)} spans, {time.time() - t1:.1f}s")
        for field, ss in by_field.items():
            shown = ", ".join(f"{s['text']} ({s['conf']:.2f})" for s in ss[:3])
            more = f"  ... +{len(ss) - 3} more" if len(ss) > 3 else ""
            print(f"   {field:16} {shown[:90]}{more}")

        truth_file = SAMPLES / (f.stem.replace("_scan", "") + "_truth.json")
        print("   --- check against truth ---")
        h, c = check(spans, truth_file, page_text(words)[0])
        hits += h
        total += c

    print(f"\nfields correct: {hits}/{total} ({100 * hits / max(1, total):.1f}%)")
    print("STEP 4 PASSED" if total and hits / total >= 0.85 else "STEP 4: send me this output")
