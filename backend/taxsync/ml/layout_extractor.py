"""LayoutLMv3 field extractor (primary extractor).

Same input as in training:
  words  = OCR words of the page (taxsync.ocr.engine), in reading order
  boxes  = 0..1000 boxes (taxsync.ocr.engine.layoutlm_boxes)
  image  = the page, RGB, resized to 224x224 with cv2.INTER_AREA
Long pages are split into 512-token windows with a 128-token overlap. Every word takes the label from the
window in which it sits most centrally (same merge rule as in the Colab evaluation).

Runtime: PyTorch, or ONNX Runtime when scripts/export_layoutlm_onnx.py has exported the model and checked that
it gives the same labels (models/layoutlmv3/onnx/). ONNX is usually 1.5-3x faster on a CPU, the int8 version
faster still and 4x smaller. Choose with LAYOUT_BACKEND in .env (auto / torch / onnx / onnx-int8); if the ONNX
file cannot be loaded, PyTorch is used.
"""
import json
import logging
import os
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image
from transformers import AutoConfig, AutoProcessor, LayoutLMv3ForTokenClassification

from config import LAYOUT_BACKEND, LAYOUT_DIR
from taxsync.ocr.engine import layoutlm_boxes

log = logging.getLogger("taxsync.models")
ONNX_FILES = {"onnx": "model.onnx", "onnx-int8": "model.int8.onnx"}


def pick_onnx(model_dir, backend):
    """-> path of the ONNX file to use, or None for PyTorch"""
    folder = Path(model_dir) / "onnx"
    if backend in ONNX_FILES:
        f = folder / ONNX_FILES[backend]
        if not f.exists():
            log.warning("LAYOUT_BACKEND=%s but %s is missing - run scripts/export_layoutlm_onnx.py", backend, f)
            return None
        return f
    if backend != "auto":
        return None
    try:
        rec = json.loads((folder / "export_report.json").read_text()).get("recommended")
    except (OSError, ValueError):
        return None
    return folder / rec if rec and (folder / rec).exists() else None

MAX_LEN = 512
STRIDE = 128
IMG_SIZE = 224
BATCH = 4


class LayoutExtractor:
    def __init__(self, model_dir=LAYOUT_DIR, device=None, backend=None):
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        torch.set_num_threads(max(1, os.cpu_count() or 1))
        self.processor = AutoProcessor.from_pretrained(model_dir, apply_ocr=False)
        self.tokenizer = self.processor.tokenizer
        self.image_processor = self.processor.image_processor
        self.model = self.session = None
        self.backend = "torch"
        onnx_file = pick_onnx(model_dir, (backend or LAYOUT_BACKEND).lower())
        if onnx_file:
            try:
                import onnxruntime as ort
                so = ort.SessionOptions()
                so.intra_op_num_threads = max(1, os.cpu_count() or 1)
                prov = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
                self.session = ort.InferenceSession(str(onnx_file), so, providers=prov)
                self.inputs = {i.name for i in self.session.get_inputs()}
                self.backend = f"onnx ({onnx_file.name})"
                self.id2label = {int(k): v for k, v in AutoConfig.from_pretrained(model_dir).id2label.items()}
            except Exception as e:                       # missing onnxruntime, broken file: PyTorch still works
                log.warning("ONNX model could not be loaded (%s: %s) - using PyTorch", type(e).__name__, e)
                self.session = None
        if self.session is None:
            self.model = LayoutLMv3ForTokenClassification.from_pretrained(model_dir).to(self.device).eval()
            self.id2label = {int(k): v for k, v in self.model.config.id2label.items()}
        log.info("LayoutLMv3 runtime: %s", self.backend)

    def _logits(self, input_ids, attention_mask, bbox, pixel_values):
        if self.session is not None:
            feeds = {"input_ids": input_ids.numpy(), "attention_mask": attention_mask.numpy(), "bbox": bbox.numpy(),
                     "pixel_values": pixel_values.numpy().astype(np.float32)}
            return torch.from_numpy(self.session.run(["logits"], {k: v for k, v in feeds.items() if k in self.inputs})[0])
        return self.model(input_ids=input_ids.to(self.device), attention_mask=attention_mask.to(self.device),
                          bbox=bbox.to(self.device), pixel_values=pixel_values.to(self.device)).logits

    # ------------------------------------------------------------------ prediction per word
    @torch.inference_mode()
    def predict_words(self, page_bgr, words, width=None, height=None):
        """-> list (one per word) of (label, probability)."""
        if not words:
            return []
        h, w = page_bgr.shape[:2]
        texts = [x["text"] for x in words]
        boxes = layoutlm_boxes(words, width or w, height or h)

        enc = self.tokenizer(texts, boxes=boxes, truncation=True, max_length=MAX_LEN, stride=STRIDE,
                             padding="max_length", return_overflowing_tokens=True, return_tensors="pt")
        n_win = enc["input_ids"].shape[0]
        word_ids = [enc.word_ids(i) for i in range(n_win)]

        img = cv2.resize(page_bgr, (IMG_SIZE, IMG_SIZE), interpolation=cv2.INTER_AREA)
        pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        pixel = self.image_processor(images=pil, return_tensors="pt")["pixel_values"]

        probs = []
        for s in range(0, n_win, BATCH):
            e = min(n_win, s + BATCH)
            logits = self._logits(enc["input_ids"][s:e], enc["attention_mask"][s:e], enc["bbox"][s:e],
                                  pixel.repeat(e - s, 1, 1, 1))
            probs.append(logits.softmax(-1).float().cpu())
        probs = torch.cat(probs).numpy()                           # (windows, 512, labels)

        best = [None] * len(words)                                 # (centrality, label_id, prob)
        for wi, ids in enumerate(word_ids):
            positions = [j for j, wid in enumerate(ids) if wid is not None]
            if not positions:
                continue
            lo, hi = positions[0], positions[-1]
            centre = (lo + hi) / 2
            seen = set()
            for j in positions:
                wid = ids[j]
                if wid in seen:                                    # first sub-token of each word only
                    continue
                seen.add(wid)
                score = -abs(j - centre)
                if best[wid] is None or score > best[wid][0]:
                    k = int(probs[wi, j].argmax())
                    best[wid] = (score, k, float(probs[wi, j, k]))
        return [("O", 0.0) if b is None else (self.id2label[b[1]], b[2]) for b in best]

    # ------------------------------------------------------------------ word labels -> spans
    @staticmethod
    def to_spans(words, labels, page_no=0):
        spans, cur = [], None
        for i, (w, (lab, p)) in enumerate(zip(words, labels)):
            if lab == "O":
                cur = None
                continue
            tag, field = lab.split("-", 1)
            if tag == "B" or cur is None or cur["field"] != field:
                cur = {"field": field, "words": [], "probs": [], "idx": [], "page": page_no}
                spans.append(cur)
            cur["words"].append(w)
            cur["probs"].append(p)
            cur["idx"].append(i)
        out = []
        for s in spans:
            ws = s["words"]
            out.append({
                "field": s["field"],
                "text": " ".join(x["text"] for x in ws),
                "conf": round(float(np.mean(s["probs"])), 4),
                "page": s["page"],
                "box": [min(x["box"][0] for x in ws), min(x["box"][1] for x in ws),
                        max(x["box"][2] for x in ws), max(x["box"][3] for x in ws)],
                "line": list(ws[0]["line"]),
                "word_idx": s["idx"],
                "source": "layoutlmv3",
            })
        return out

    def extract(self, page_bgr, words, page_no=0):
        return self.to_spans(words, self.predict_words(page_bgr, words), page_no)
