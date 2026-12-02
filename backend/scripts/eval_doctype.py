"""Accuracy on the eval pack (tests/eval_doctype): CNN alone vs CNN + keywords.
All pages use layouts the models never saw in training, with scan noise.

Usage (from backend/):  python scripts/eval_doctype.py
"""
import csv
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import BASE_DIR                          # noqa: E402
from taxsync.ml.classifier import DocClassifier      # noqa: E402
from taxsync.ml.doc_type import decide               # noqa: E402
from taxsync.ocr.engine import ocr_image, page_text  # noqa: E402
from taxsync.ocr.pdf import load_pages               # noqa: E402

PACK = BASE_DIR / "tests" / "eval_doctype"

if __name__ == "__main__":
    rows = list(csv.DictReader(open(PACK / "labels.csv", encoding="utf-8")))
    clf = DocClassifier()
    per = defaultdict(Counter)
    ask = 0
    t0 = time.time()
    for i, r in enumerate(rows, 1):
        f = PACK / r["file"]
        page = load_pages(f.read_bytes(), f.name, max_pages=1)[0]
        cnn = clf.classify(page)
        final = decide(cnn, page_text(ocr_image(page))[0])
        c = r["doc_type"]
        per[c]["n"] += 1
        per[c]["cnn"] += cnn["doc_type"] == c
        per[c]["final"] += final["doc_type"] == c
        per[c]["ask"] += final["uncertain"]
        ask += final["uncertain"]
        if final["doc_type"] != c:
            print(f"  wrong: {r['file']:38} true={c:15} cnn={cnn['doc_type']}({cnn['confidence']:.2f}) "
                  f"final={final['doc_type']} {final['keyword_scores']}")
        if i % 20 == 0:
            print(f"  {i}/{len(rows)} done ({time.time() - t0:.0f}s)")

    print(f"\n{'class':16}{'n':>4}{'CNN only':>11}{'CNN+keywords':>15}{'ask user':>10}")
    tn = tc = tf = 0
    for c, s in sorted(per.items()):
        tn += s["n"]; tc += s["cnn"]; tf += s["final"]
        print(f"{c:16}{s['n']:>4}{100 * s['cnn'] / s['n']:>10.1f}%{100 * s['final'] / s['n']:>14.1f}%{s['ask']:>10}")
    print(f"{'TOTAL':16}{tn:>4}{100 * tc / tn:>10.1f}%{100 * tf / tn:>14.1f}%{ask:>10}")
