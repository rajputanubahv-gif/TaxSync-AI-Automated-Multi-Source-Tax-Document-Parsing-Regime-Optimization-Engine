"""Write the training samples made from user corrections to disk, ready for retraining.

    python scripts/export_training_data.py                      -> training_data/<today>/
    python scripts/export_training_data.py --mask               -> PAN / TAN / names / account numbers replaced
                                                                   by random look-alikes and blurred in the images

Only samples with status "ready" of users who STILL have the "model improvement" consent are written.

Output (same formats as the original Colab training data):
    layoutlmv3/train.jsonl   {"id", "doc_type", "field" (the corrected one), "words", "bboxes" (0..1000),
                              "ner_tags" (BIO), "image"}
    layoutlmv3/images/*.jpg
    spacy/train.jsonl        {"text", "entities": [[start, end, label], ...]}
    spacy/train.spacy        the same as a spaCy DocBin (for `spacy train` / scripts/retrain_spacy.py)
    labels.json              every BIO label used
    manifest.json            counts per document type and field

The files contain personal data from real documents (even with --mask, e.g. in addresses). Keep the folder
out of git and off shared drives, and delete it after training.
"""
import argparse
import base64
import json
import random
import re
import string
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402,F401
from taxsync.db.models import Correction, User  # noqa: E402
from taxsync.db.session import session_scope  # noqa: E402

PAN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
TAN = re.compile(r"^[A-Z]{4}[0-9]{5}[A-Z]$")
AADHAAR_GROUP = re.compile(r"^[0-9]{4}$")
PERSONAL_FIELDS = {"EMPLOYEE_NAME", "ASSESSEE_NAME", "ACCOUNT_NAME", "ACCOUNT_NO", "EMPLOYEE_PAN", "PAN",
                   "DEDUCTOR_PAN", "TAN"}


def _lookalike(word, rng):
    """random characters of the same kind in the same places (keeps the format the model has to learn)"""
    out = []
    for ch in word:
        if ch.isdigit():
            out.append(rng.choice(string.digits))
        elif ch.isalpha():
            c = rng.choice(string.ascii_uppercase)
            out.append(c if ch.isupper() else c.lower())
        else:
            out.append(ch)
    return "".join(out)


def mask_sample(sample, rng):
    """-> (words, spacy_text, indices of masked words). Same original word -> same replacement."""
    words, tags = list(sample["words"]), sample["ner_tags"]
    seen, masked = {}, []
    for i, (w, t) in enumerate(zip(words, tags)):
        field = t[2:] if t != "O" else None
        if PAN.match(w) or TAN.match(w) or field in PERSONAL_FIELDS:
            if w not in seen:
                seen[w] = _lookalike(w, rng)
            words[i] = seen[w]
            masked.append(i)
    # the spaCy text is the words joined by spaces / newlines: replace in place (same length)
    text, pos, out = sample["spacy"]["text"], 0, []
    for old, new in zip(sample["words"], words):
        k = text.find(old, pos)
        if k < 0:
            break
        out.append(text[pos:k] + new)
        pos = k + len(old)
    out.append(text[pos:])
    return words, "".join(out), masked


def _blur(jpeg_b64, bboxes, idx):
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(base64.b64decode(jpeg_b64), np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    for i in idx:
        x0, y0, x1, y1 = bboxes[i]
        a, b = max(0, int(x0 * w / 1000) - 2), max(0, int(y0 * h / 1000) - 2)
        c, d = min(w, int(x1 * w / 1000) + 2), min(h, int(y1 * h / 1000) + 2)
        if c > a and d > b:
            roi = img[b:d, a:c]
            small = cv2.resize(roi, (max(1, (c - a) // 8), max(1, (d - b) // 8)), interpolation=cv2.INTER_AREA)
            img[b:d, a:c] = cv2.resize(small, (c - a, d - b), interpolation=cv2.INTER_NEAREST)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def write_docbin(rows, path):
    try:
        import spacy
        from spacy.tokens import DocBin
    except ImportError:
        return 0
    nlp, db, n = spacy.blank("en"), DocBin(), 0
    for r in rows:
        doc = nlp.make_doc(r["text"])
        ents = [doc.char_span(a, b, label=lab, alignment_mode="expand") for a, b, lab in r["entities"]]
        ents = [e for e in ents if e is not None]
        try:
            doc.ents = ents
        except ValueError:                                 # overlapping after expansion: skip this example
            continue
        db.add(doc)
        n += 1
    db.to_disk(path)
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(ROOT / "training_data" / date.today().isoformat()))
    ap.add_argument("--mask", action="store_true", help="replace PAN/TAN/names/account numbers, blur them in images")
    ap.add_argument("--min-similarity", type=float, default=0.8,
                    help="skip samples whose corrected value matched the OCR text less closely than this")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    out = Path(a.out)
    (out / "layoutlmv3" / "images").mkdir(parents=True, exist_ok=True)
    (out / "spacy").mkdir(parents=True, exist_ok=True)
    rng = random.Random(a.seed)
    lm_rows, sp_rows, labels, fields, kinds, skipped = [], [], set(), Counter(), Counter(), Counter()

    with session_scope() as s:
        consent = {}
        for c in s.query(Correction).filter(Correction.status == "ready").order_by(Correction.created_at):
            if c.user_id not in consent:
                u = s.get(User, c.user_id)
                consent[c.user_id] = bool(u and u.consent_now("model_improvement"))
            smp = c.sample
            if not consent[c.user_id]:
                skipped["no consent"] += 1
                continue
            if not smp or smp["corrected"]["similarity"] < a.min_similarity:
                skipped["weak match"] += 1
                continue
            words, text, masked = mask_sample(smp, rng) if a.mask else (smp["words"], smp["spacy"]["text"], [])
            img_name = f"images/{c.id}.jpg"
            img = _blur(smp["image_jpeg"], smp["bboxes"], masked) if masked else base64.b64decode(smp["image_jpeg"])
            (out / "layoutlmv3" / img_name).write_bytes(img)
            lm_rows.append({"id": c.id, "doc_type": smp["doc_type"], "field": smp["corrected"]["field"],
                            "words": words, "bboxes": smp["bboxes"], "ner_tags": smp["ner_tags"], "image": img_name})
            sp_rows.append({"text": text, "entities": smp["spacy"]["entities"]})
            labels.update(t for t in smp["ner_tags"])
            fields[smp["corrected"]["field"]] += 1
            kinds[smp["doc_type"]] += 1

    with open(out / "layoutlmv3" / "train.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in lm_rows)
    with open(out / "spacy" / "train.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in sp_rows)
    n_docbin = write_docbin(sp_rows, out / "spacy" / "train.spacy")
    (out / "labels.json").write_text(json.dumps(sorted(labels, key=lambda x: (x != "O", x[2:], x)), indent=1))
    manifest = {"exported_at": datetime.now(timezone.utc).isoformat(), "samples": len(lm_rows),
                "by_doc_type": dict(kinds), "fields": dict(fields), "skipped": dict(skipped), "masked": a.mask,
                "spacy_docbin_docs": n_docbin,
                "warning": "contains personal data from real documents - keep private, delete after training"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"{len(lm_rows)} sample(s) -> {out}")
    for k, v in fields.most_common():
        print(f"  {k:<16} {v}")
    if skipped:
        print("skipped:", dict(skipped))


if __name__ == "__main__":
    main()
