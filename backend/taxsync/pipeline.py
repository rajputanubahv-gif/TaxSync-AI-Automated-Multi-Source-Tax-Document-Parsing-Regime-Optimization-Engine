"""End-to-end flow (models are loaded ONCE and reused for every request):

  file bytes -> pages (PDF/JPG/PNG) -> OCR every page
             -> document type (CNN on page 1 + OCR keywords)
             -> fields per page (LayoutLMv3 primary + spaCy backup, merged)
             -> structured + validated record
  all records of one user -> cross-document checks -> Old vs New regime tax
"""
import time

import config  # noqa: F401  (paths, TF log level)
from taxsync.extraction.fields import build_record
from taxsync.extraction.merge import merge_spans
from taxsync.ocr.engine import ocr_image, page_text
from taxsync.extraction.part_b import best_part_b, looks_like_part_b
from taxsync.ocr.pdf import load_pages, pdf_text_words
from taxsync.serialize import from_jsonable, to_jsonable
from taxsync.tax.itg_adapter import compute_tax
from taxsync.validation.cross_checks import cross_check

LOW_CONF = 0.60
TAX_DOCS = {"form16", "form26as", "bank_statement"}


def _noop(stage, fraction):
    pass


class Pipeline:
    def __init__(self, load_models=True):
        self.classifier = self.layout = self.ner = None
        self.load_seconds = 0.0
        if load_models:
            from taxsync.ml.classifier import DocClassifier
            from taxsync.ml.layout_extractor import LayoutExtractor
            from taxsync.ml.ner_extractor import NerExtractor
            t0 = time.time()
            self.classifier = DocClassifier()
            self.layout = LayoutExtractor()
            self.ner = NerExtractor()
            self.load_seconds = round(time.time() - t0, 1)

    def warm_up(self):
        """one tiny prediction per model, so the first real upload does not pay for graph building"""
        import numpy as np
        page = np.full((400, 300, 3), 255, np.uint8)
        words = [{"text": "Form", "box": [10, 10, 60, 30], "conf": 99.0, "line": (0, 0, 0)},
                 {"text": "16", "box": [70, 10, 100, 30], "conf": 99.0, "line": (0, 0, 0)}]
        self.classifier.classify(page)
        self.layout.extract(page, words)
        self.ner.extract(words)

    # ------------------------------------------------------------------ one document
    def process_document(self, data: bytes, filename: str, doc_type: str | None = None, progress=None) -> dict:
        """doc_type: pass it when the user already picked the type (skips the classifier).
        progress(stage_text, fraction_0_to_1) is called as the work goes on (live progress bar)."""
        from taxsync.ml.doc_type import decide
        progress = progress or _noop
        t0 = time.time()
        progress("Opening the file", 0.02)
        pages = load_pages(data, filename)
        n = len(pages)
        ocr = []
        for i, p in enumerate(pages):
            progress(f"Reading text, page {i + 1} of {n}", 0.05 + 0.40 * i / n)
            ocr.append(ocr_image(p))

        progress("Recognising the document type", 0.47)
        if doc_type:
            dt = {"doc_type": doc_type, "confidence": 1.0, "uncertain": False, "source": "user"}
        else:
            dt = decide(self.classifier.classify(pages[0]), page_text(ocr[0])[0])

        texts = [page_text(w)[0] for w in ocr]
        part_b_pages = [i for i, t in enumerate(texts) if looks_like_part_b(t)]
        if part_b_pages and dt["doc_type"] != "form16" and not doc_type:
            dt = {**dt, "doc_type": "form16", "source": "Part B keywords", "uncertain": False}

        spans, part_b = [], None
        if dt["doc_type"] in TAX_DOCS:
            todo = [i for i, w in enumerate(ocr) if w and not (dt["doc_type"] == "form16" and i in part_b_pages)]
            for k, i in enumerate(todo):
                progress(f"Finding fields with LayoutLMv3 + spaCy, page {i + 1} of {n}", 0.52 + 0.33 * k / max(1, len(todo)))
                spans += merge_spans(self.layout.extract(pages[i], ocr[i], page_no=i),
                                     self.ner.extract(ocr[i], page_no=i))
        if dt["doc_type"] == "form16" and part_b_pages:
            progress("Reading Form 16 Part B and checking its totals", 0.88)
            layer = pdf_text_words(data) if filename.lower().endswith(".pdf") else []
            reads = [best_part_b(pages[i], layer[i] if i < len(layer) else None) for i in part_b_pages]
            part_b = max(reads, key=lambda pb: (sum(1 for c in pb["checks"] if c["ok"]), len(pb["items"])))
            part_b["pages"] = part_b_pages
        progress("Validating PAN, TAN, amounts and dates", 0.95)
        rec = build_record(dt["doc_type"], spans, part_b)
        rec.update(file=filename, pages=n, words=sum(len(w) for w in ocr), doc_type_detail=dt,
                   seconds=round(time.time() - t0, 1),
                   page_sizes=[[int(p.shape[1]), int(p.shape[0])] for p in pages],
                   # every field the models found, with its box on the page (document viewer)
                   spans=[{"field": x["field"], "text": str(x["text"])[:80], "conf": x.get("conf"), "page": x["page"],
                           "box": [int(v) for v in x["box"]], "source": x.get("source"),
                           "agreed": bool(x.get("agreed"))} for x in spans])
        rec["review"] = review_flags(rec)
        progress("Done", 1.0)
        return rec

    # ------------------------------------------------------------------ all documents of one user
    def process_case(self, files, user=None) -> dict:
        """files: list of (bytes, filename) or (bytes, filename, doc_type)"""
        records = [self.process_document(*f) for f in files]
        return finish_case(records, user)


def review_flags(rec):
    """what the Review page should highlight"""
    flags = []
    dt = rec.get("doc_type_detail") or {}
    if dt.get("uncertain"):
        flags.append({"field": "doc_type", "reason": "document type uncertain - please confirm"})
    for k, v in (rec.get("fields") or {}).items():
        if not v.get("valid"):
            flags.append({"field": k, "reason": "invalid format"})
        elif v.get("conf") is not None and v["conf"] < LOW_CONF and not v.get("agreed"):
            flags.append({"field": k, "reason": f"low confidence ({v['conf']:.2f})"})
    for i in rec.get("issues", []):
        if i["level"] in ("error", "warning"):
            flags.append({"field": i["field"], "reason": i["message"]})
    return {"needed": bool(flags), "flags": flags}


def finish_case(records, user=None) -> dict:
    """cross-checks + tax for records (Python objects). Also used after the user edits records."""
    tax_records = [r for r in records if r["doc_type"] in TAX_DOCS]
    checks = cross_check(tax_records)
    tax = compute_tax(tax_records, user)
    return {"documents": records, "cross_checks": checks, "tax": tax,
            "needs_review": any(r.get("review", {}).get("needed") for r in records)
            or any(c["level"] == "error" for c in checks)}


def recompute_from_json(result_json: dict, user=None) -> dict:
    """the Review page sends the (edited) documents back -> fresh cross-checks + tax, as JSON"""
    records = [from_jsonable(r) for r in result_json["documents"]]
    for r in records:
        r["review"] = review_flags(r)
    return to_jsonable(finish_case(records, user))
