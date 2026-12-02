"""Step 5 check: spaCy alone, LayoutLMv3 alone, and the merged result on the sample documents.

Usage (from backend/):  python scripts/test_ner.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _truth import check                                  # noqa: E402
from config import BASE_DIR                               # noqa: E402
from taxsync.extraction.merge import merge_spans          # noqa: E402
from taxsync.ml.layout_extractor import LayoutExtractor   # noqa: E402
from taxsync.ml.ner_extractor import NerExtractor         # noqa: E402
from taxsync.ocr.engine import ocr_image, page_text       # noqa: E402
from taxsync.ocr.pdf import load_pages                    # noqa: E402

SAMPLES = BASE_DIR / "tests" / "samples"

if __name__ == "__main__":
    t0 = time.time()
    ner = NerExtractor()
    lay = LayoutExtractor()
    print(f"spaCy + LayoutLMv3 loaded in {time.time() - t0:.1f}s")

    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in {".pdf", ".jpg"} and "other" not in p.name)
    totals = {"spaCy": [0, 0], "LayoutLMv3": [0, 0], "MERGED": [0, 0]}
    for f in files:
        page = load_pages(f.read_bytes(), f.name, max_pages=1)[0]
        words = ocr_image(page)
        text = page_text(words)[0]
        sp = ner.extract(words)
        ly = lay.extract(page, words)
        mg = merge_spans(ly, sp)
        truth = SAMPLES / (f.stem.replace("_scan", "") + "_truth.json")
        print(f"\n=== {f.name} === spaCy {len(sp)} spans | LayoutLMv3 {len(ly)} | merged {len(mg)} "
              f"({sum(s.get('agreed', False) for s in mg)} agreed by both)")
        for name, spans in (("spaCy", sp), ("LayoutLMv3", ly), ("MERGED", mg)):
            print(f"  [{name}]")
            h, c = check(spans, truth, text, indent="    ")
            totals[name][0] += h
            totals[name][1] += c

    print()
    for name, (h, c) in totals.items():
        print(f"{name:11} fields correct: {h}/{c} ({100 * h / max(1, c):.1f}%)")
    m = totals["MERGED"]
    print("STEP 5 PASSED" if m[1] and m[0] >= totals["LayoutLMv3"][0] else "STEP 5: send me this output")
