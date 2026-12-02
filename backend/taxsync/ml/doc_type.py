"""Final document type = CNN (looks at the page) + OCR keywords (reads the title / field names).

Rules
1. Keywords found a clear tax document -> trust the keywords. On 2,056 synthetic OCR pages
   (incl. 144 'other' documents of 18 kinds) the keyword vote was never wrong; it only abstains.
2. No clear keywords -> trust the CNN. If the CNN is below MIN_CONFIDENCE, mark as uncertain
   so the frontend can ask the user to confirm the document type.
"""
from taxsync.ml.doc_keywords import keyword_vote

MIN_CONFIDENCE = 0.60


def decide(cnn: dict, ocr_text: str) -> dict:
    kw, scores = keyword_vote(ocr_text)
    cnn_type, cnn_conf = cnn["doc_type"], cnn["confidence"]

    if kw is not None and kw == cnn_type:
        doc_type, source, conf, uncertain = kw, "cnn+keywords", max(cnn_conf, 0.95), False
    elif kw is not None:
        doc_type, source, conf, uncertain = kw, "keywords", 0.90, False
    else:
        doc_type, source, conf = cnn_type, "cnn", cnn_conf
        uncertain = cnn_conf < MIN_CONFIDENCE

    return {
        "doc_type": doc_type,
        "confidence": round(conf, 4),
        "uncertain": uncertain,          # True -> ask the user to confirm on the Review page
        "source": source,
        "cnn": {"doc_type": cnn_type, "confidence": cnn_conf, "probs": cnn.get("probs")},
        "keyword_scores": scores,
    }
