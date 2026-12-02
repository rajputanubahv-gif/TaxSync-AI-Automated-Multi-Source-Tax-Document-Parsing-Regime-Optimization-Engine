"""Fine-tune the LayoutLMv3 field model on exported correction samples.

    python scripts/export_training_data.py --mask
    python scripts/retrain_layoutlm.py --data training_data/2026-10-30 --base-data path/to/original_layoutlm_data

Inputs are encoded exactly like at inference time (taxsync/ml/layout_extractor.py): OCR words, 0..1000 boxes,
the page resized to 224 x 224 with INTER_AREA, 512-token windows with a 128-token overlap, the label on the
first sub-token of each word. The label set of the current model is kept (a sample label the model does not
know is trained as "O" and reported).

--base-data  the ORIGINAL training data in the same layout (a folder with train.jsonl + images, or the
             .jsonl itself). Strongly recommended: a few hundred corrections alone make the model forget
             the rest ("catastrophic forgetting"); old examples are mixed into every epoch (rehearsal).

The result goes to models/layoutlmv3_retrained_<date>; the running model is never touched. It is saved only if
it is not worse on the held-out samples (--force saves anyway). Swap folders with the server stopped.
A CPU works for a few hundred samples (minutes); a GPU (Colab) is better for a full retrain.
"""
import argparse
import json
import math
import random
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from transformers import AutoProcessor, LayoutLMv3ForTokenClassification  # noqa: E402

import config  # noqa: E402
from taxsync.ml.layout_extractor import IMG_SIZE, MAX_LEN, STRIDE, LayoutExtractor  # noqa: E402


def load_rows(path):
    path = Path(path)
    if path.is_dir():
        path = path / "layoutlmv3" / "train.jsonl" if (path / "layoutlmv3").is_dir() else path / "train.jsonl"
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    for r in rows:
        r["image"] = str(path.parent / r["image"])
    return rows


def page_image(row):
    img = cv2.imread(row["image"], cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(row["image"])
    return img


def encode(row, proc, label2id, unknown):
    """one sample -> list of 512-token windows (dicts of tensors), like layout_extractor.predict_words"""
    img = cv2.resize(page_image(row), (IMG_SIZE, IMG_SIZE), interpolation=cv2.INTER_AREA)
    pixel = proc.image_processor(images=Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)),
                                 return_tensors="pt")["pixel_values"][0]
    labels = []
    for t in row["ner_tags"]:
        if t not in label2id:
            unknown[t] = unknown.get(t, 0) + 1
        labels.append(label2id.get(t, label2id["O"]))
    boxes = [[max(0, min(1000, int(v))) for v in b] for b in row["bboxes"]]
    enc = proc.tokenizer(row["words"], boxes=boxes, word_labels=labels, truncation=True, max_length=MAX_LEN,
                         stride=STRIDE, padding="max_length", return_overflowing_tokens=True, return_tensors="pt")
    return [{"input_ids": enc["input_ids"][i], "attention_mask": enc["attention_mask"][i], "bbox": enc["bbox"][i],
             "labels": enc["labels"][i], "pixel_values": pixel} for i in range(enc["input_ids"].shape[0])]


def spans(tags):
    out, cur = set(), None
    for i, t in enumerate(list(tags) + ["O"]):
        if t == "O" or t.startswith("B-") or (cur and t[2:] != cur[0]):
            if cur:
                out.add((cur[0], cur[1], i))
            cur = None
        if t != "O" and cur is None:
            cur = (t[2:], i)
    return out


def evaluate(model, proc, rows, device):
    """entity-level precision / recall / F1 over whole pages, plus: is the CORRECTED field now found exactly?"""
    ex = LayoutExtractor.__new__(LayoutExtractor)
    ex.device, ex.processor, ex.model, ex.session = device, proc, model, None
    ex.tokenizer, ex.image_processor = proc.tokenizer, proc.image_processor
    ex.id2label = {int(k): v for k, v in model.config.id2label.items()}
    model.eval()
    tp = fp = fn = fixed = n_fixed = 0
    for r in rows:
        words = [{"text": w, "box": b} for w, b in zip(r["words"], r["bboxes"])]
        pred = [lab for lab, _ in ex.predict_words(page_image(r), words, width=1000, height=1000)]
        g, p = spans(r["ner_tags"]), spans(pred)
        tp, fp, fn = tp + len(g & p), fp + len(p - g), fn + len(g - p)
        if r.get("field"):
            n_fixed += 1
            fixed += any(s in p for s in g if s[0] == r["field"])
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"p": round(prec, 4), "r": round(rec, 4), "f": round(f1, 4),
            "corrected_field_found": round(fixed / n_fixed, 4) if n_fixed else None}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", required=True, help="folder written by export_training_data.py")
    ap.add_argument("--base-data", help="original training data (folder with train.jsonl + images)")
    ap.add_argument("--model", default=str(config.LAYOUT_DIR))
    ap.add_argument("--out", default=str(config.MODELS_DIR / f"layoutlmv3_retrained_{date.today():%Y%m%d}"))
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=1e-5, help="small: we adjust a trained model, not train a new one")
    ap.add_argument("--batch", type=int, default=2)
    ap.add_argument("--dev", type=float, default=0.2)
    ap.add_argument("--base-ratio", type=float, default=3.0, help="old pages per new page in each epoch")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    random.seed(a.seed)
    torch.manual_seed(a.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    proc = AutoProcessor.from_pretrained(a.model, apply_ocr=False)
    model = LayoutLMv3ForTokenClassification.from_pretrained(a.model).to(device)
    label2id = {k: int(v) for k, v in model.config.label2id.items()}

    new = load_rows(a.data)
    if not new:
        sys.exit("no samples in " + a.data)
    random.shuffle(new)
    n_dev = max(1, int(len(new) * a.dev)) if len(new) >= 5 else 0
    dev, train = new[:n_dev], new[n_dev:]
    base = load_rows(a.base_data) if a.base_data else []
    if not base:
        print("WARNING: no --base-data: training only on corrections can make the model forget; max 2 epochs")
        a.epochs = min(a.epochs, 2)
    if not dev:
        print("WARNING: fewer than 5 samples - the score is measured on the training samples themselves")
    check = dev or train

    before = evaluate(model, proc, check, device)
    print(f"before: P {before['p']:.3f}  R {before['r']:.3f}  F {before['f']:.3f}  "
          f"corrected field found {before['corrected_field_found']}")

    unknown, cache = {}, {}

    def windows(row, key):
        if key not in cache:
            cache[key] = encode(row, proc, label2id, unknown)
        return cache[key]

    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
    per_epoch = len(train) + min(len(base), int(len(train) * a.base_ratio))
    steps = max(1, a.epochs * math.ceil(per_epoch * 1.5 / a.batch))        # ~1.5 windows per page
    warm = max(1, steps // 10)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min((s + 1) / warm, max(0.0, (steps - s) / (steps - warm + 1))))
    t0 = time.time()
    for ep in range(a.epochs):
        model.train()
        pages = [("n", i, r) for i, r in enumerate(train)]
        pages += [("b", i, base[i]) for i in random.sample(range(len(base)), min(len(base), int(len(train) * a.base_ratio)))]
        wins = [w for kind, i, r in pages for w in windows(r, (kind, i))]
        random.shuffle(wins)
        total, n = 0.0, 0
        for s in range(0, len(wins), a.batch):
            batch = {k: torch.stack([w[k] for w in wins[s:s + a.batch]]).to(device) for k in wins[0]}
            loss = model(**batch).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            total, n = total + float(loss), n + 1
        print(f"epoch {ep + 1}/{a.epochs}  loss {total / max(1, n):.4f}  ({len(wins)} windows, {time.time() - t0:.0f}s)")
    if unknown:
        print("labels the model does not have (trained as O):", unknown)

    after = evaluate(model, proc, check, device)
    print(f"after:  P {after['p']:.3f}  R {after['r']:.3f}  F {after['f']:.3f}  "
          f"corrected field found {after['corrected_field_found']}")
    if after["f"] + 0.01 < before["f"] and not a.force:
        print("NOT saved: the held-out score got worse (add --base-data or more samples, or use --force)")
        return 2
    out = Path(a.out)
    model.save_pretrained(out)
    proc.save_pretrained(out)
    (out / "retrain_report.json").write_text(json.dumps(
        {"from": a.model, "new_samples": len(new), "dev_samples": len(dev), "base_pages": len(base),
         "epochs": a.epochs, "lr": a.lr, "unknown_labels": unknown, "before": before, "after": after,
         "seconds": round(time.time() - t0)}, indent=1))
    print("saved ->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
