"""Corrections -> training samples (only for users who gave the optional "model improvement" consent).

When the user corrects a field on the Check numbers page, the page that holds that field is turned into one
training example in exactly the shape the two models were trained on:

  LayoutLMv3   words (OCR, reading order), bboxes (0..1000), ner_tags (BIO), page image
  spaCy        text (same line = space, new line = newline) + entities [start, end, label]

How a page is labelled:
  * every field the models found on that page keeps its label (the user reviewed the page and left it), and
  * the corrected field is labelled where its corrected value actually is on the page. The words are found by
    value (amounts and dates compared after cleaning, so "1,50,000.00" matches 150000) or, when OCR misread
    a character, by a close text match (similarity >= MIN_SIMILARITY), nearest to where the model had looked.
If the corrected value is not on the page at all (typed from memory, or on a page the models do not read),
the sample is marked "unaligned" and never used for training.
"""
import base64
import re
from difflib import SequenceMatcher

import cv2

from taxsync.extraction.fields import MONEY_FIELDS, DATE_FIELDS, YEAR_FIELDS, clean_value
from taxsync.extraction.part_b import looks_like_part_b
from taxsync.ocr.engine import layoutlm_boxes, page_text

MAX_WORDS = 10                 # longest field (names, addresses of a few words)
MIN_SIMILARITY = 0.80
IMAGE_LONG_SIDE = 1000         # stored page image (LayoutLMv3 itself uses 224 x 224)
MAX_PAGES_SEARCHED = 4

_norm_re = re.compile(r"[^0-9A-Z]")


def norm(s):
    return _norm_re.sub("", str(s or "").upper())


def _same_value(field, text, value):
    """True when the words say the same thing as the corrected value (after the field's own cleaning)"""
    if field in MONEY_FIELDS | DATE_FIELDS | YEAR_FIELDS:
        v, ok = clean_value(field, text)
        return ok and str(v) == str(value)
    return False


def _centre(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def find_value(words, field, value, typed=None, near=None):
    """-> (start, end, similarity) of the best run of words for the corrected value, or None.
    near: the box where the model had found the field (ties go to the run closest to it)."""
    target = norm(typed if typed is not None else value)
    if not target:
        return None
    best = None
    for i in range(len(words)):
        text = ""
        for j in range(i, min(len(words), i + MAX_WORDS)):
            if j > i and tuple(words[j]["line"]) != tuple(words[j - 1]["line"]):
                break                                           # a field never continues on the next line
            text = (text + " " + words[j]["text"]).strip()
            n = norm(text)
            if not n or len(n) > 2 * len(target) + 4:
                break
            if n == target or n == norm(value) or _same_value(field, text, value):
                sim = 1.0
            else:
                if abs(len(n) - len(target)) > max(2, len(target) // 4):
                    continue
                sim = SequenceMatcher(None, n, target).ratio()
                if sim < MIN_SIMILARITY or len(target) < 4:
                    continue
            dist = 0.0
            if near:
                box = [min(w["box"][0] for w in words[i:j + 1]), min(w["box"][1] for w in words[i:j + 1]),
                       max(w["box"][2] for w in words[i:j + 1]), max(w["box"][3] for w in words[i:j + 1])]
                (x1, y1), (x2, y2) = _centre(box), _centre(near)
                dist = abs(x1 - x2) + abs(y1 - y2)
            key = (sim, -dist, -(j - i))
            if best is None or key > best[0]:
                best = (key, i, j + 1, sim)
    return None if best is None else (best[1], best[2], round(best[3], 3))


def _inside(word_box, span_box, pad=4):
    cx, cy = _centre(word_box)
    return span_box[0] - pad <= cx <= span_box[2] + pad and span_box[1] - pad <= cy <= span_box[3] + pad


def label_page(words, spans, field, start, end):
    """BIO tags for one page: the spans the models found (minus the corrected field) + the corrected run."""
    tags = ["O"] * len(words)
    for s in spans:
        if s["field"] == field:
            continue
        want = norm(s.get("text"))
        idx = [k for k, w in enumerate(words) if _inside(w["box"], s["box"]) and norm(w["text"]) and norm(w["text"]) in want]
        if not idx or any(tags[k] != "O" for k in idx):
            continue
        for n, k in enumerate(idx):
            tags[k] = ("B-" if n == 0 else "I-") + s["field"]
    for k in range(start, end):
        tags[k] = ("B-" if k == start else "I-") + field
    return tags


def spacy_example(words, tags):
    """the same page as spaCy training data: text + [start, end, label] character spans"""
    text, offsets = page_text(words)
    ents, cur = [], None
    for k, t in enumerate(tags):
        if t == "O" or t.startswith("B-") or (cur and cur[2] != t[2:]):
            if cur:
                ents.append(cur)
            cur = None
        if t != "O":
            if cur is None:
                cur = [offsets[k][0], offsets[k][1], t[2:]]
            else:
                cur[1] = offsets[k][1]
    if cur:
        ents.append(cur)
    return {"text": text, "entities": ents}


def _jpeg(page_bgr):
    h, w = page_bgr.shape[:2]
    k = min(1.0, IMAGE_LONG_SIDE / max(h, w))
    img = cv2.resize(page_bgr, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else page_bgr
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return base64.b64encode(buf.tobytes()).decode() if ok else None


def build_sample(pages, rec, field, ocr, sample_id=None):
    """pages: page images (BGR) of the stored file; rec: the document record after the edit;
    ocr: function page -> words (the pipeline's own OCR, so training matches what the model sees).
    -> (status, sample): status "ready" or "unaligned"."""
    f = (rec.get("fields") or {}).get(field) or {}
    value, typed = f.get("value"), f.get("raw")
    if value in (None, ""):
        return "unaligned", None
    spans = rec.get("spans") or []
    old = [s for s in spans if s["field"] == field]
    sizes = rec.get("page_sizes") or []

    order = list(dict.fromkeys([s["page"] for s in old if s["page"] < len(pages)]))
    order += [i for i in range(len(pages)) if i not in order]
    best = None
    for i in order[:MAX_PAGES_SEARCHED]:
        words = ocr(pages[i])
        if rec.get("doc_type") == "form16" and looks_like_part_b(page_text(words)[0]):
            continue                                        # Part B is read by rules, not by the models
        h, w = pages[i].shape[:2]
        sx, sy = (w / sizes[i][0], h / sizes[i][1]) if i < len(sizes) and sizes[i][0] else (1, 1)
        scale = lambda b: [b[0] * sx, b[1] * sy, b[2] * sx, b[3] * sy]  # noqa: E731
        near = next((scale(s["box"]) for s in old if s["page"] == i), None)
        hit = find_value(words, field, value, typed, near)
        if hit and (best is None or hit[2] > best[1][2]):
            page_spans = [{**s, "box": scale(s["box"])} for s in spans if s["page"] == i]
            best = (i, hit, words, page_spans)
        if hit and hit[2] == 1.0:
            break
    if best is None:
        return "unaligned", None

    i, (start, end, sim), words, page_spans = best
    tags = label_page(words, page_spans, field, start, end)
    h, w = pages[i].shape[:2]
    sample = {
        "id": sample_id, "doc_type": rec.get("doc_type"), "page": i, "width": w, "height": h,
        "words": [x["text"] for x in words],
        "bboxes": layoutlm_boxes(words, w, h),
        "ner_tags": tags,
        "spacy": spacy_example(words, tags),
        "corrected": {"field": field, "value": str(value), "matched": " ".join(x["text"] for x in words[start:end]),
                      "similarity": sim, "model_had": next((s.get("text") for s in old), None)},
        "image_jpeg": _jpeg(pages[i]),
    }
    return "ready", sample
