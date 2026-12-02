"""Step 3 check: CNN alone vs CNN + OCR keywords on every sample in tests/samples.

Usage (from backend/):  python scripts/test_cnn.py
                        python scripts/test_cnn.py path\\to\\your_file.pdf
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import BASE_DIR                          # noqa: E402
from taxsync.ml.classifier import DocClassifier      # noqa: E402
from taxsync.ml.doc_type import decide               # noqa: E402
from taxsync.ocr.engine import ocr_image, page_text  # noqa: E402
from taxsync.ocr.pdf import load_pages               # noqa: E402

SAMPLES = BASE_DIR / "tests" / "samples"


def expected_from_name(name: str):
    for c in ("bank_statement", "form16", "form26as", "other"):
        if c in name:
            return c
    return None


if __name__ == "__main__":
    t0 = time.time()
    clf = DocClassifier()
    print(f"CNN loaded in {time.time() - t0:.1f}s | classes {clf.classes}\n")

    files = [Path(a) for a in sys.argv[1:]] or sorted(p for p in SAMPLES.iterdir()
                                                       if p.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png"})
    cnn_ok = final_ok = total = 0
    for f in files:
        page = load_pages(f.read_bytes(), f.name, max_pages=1)[0]
        cnn = clf.classify(page)
        text, _ = page_text(ocr_image(page))
        r = decide(cnn, text)
        exp = expected_from_name(f.name)
        if exp:
            total += 1
            cnn_ok += cnn["doc_type"] == exp
            final_ok += r["doc_type"] == exp
        mark = lambda t: "" if exp is None else ("OK" if t == exp else "WRONG")
        print(f"{f.name}")
        print(f"   CNN only : {cnn['doc_type']:15} {cnn['confidence']:.3f}  {mark(cnn['doc_type'])}")
        print(f"   FINAL    : {r['doc_type']:15} {r['confidence']:.3f}  {mark(r['doc_type'])}"
              f"   source={r['source']}{'  [ask user]' if r['uncertain'] else ''}")
        print(f"   keywords : {r['keyword_scores']}")

    print(f"\nCNN only      : {cnn_ok}/{total}")
    print(f"CNN + keywords: {final_ok}/{total}")
    print("STEP 3 PASSED" if total and final_ok == total else "STEP 3: send me this output")
