"""Export the LayoutLMv3 model to ONNX, check it gives the same labels, and measure the speed-up.

    pip install onnx onnxruntime
    python scripts/export_layoutlm_onnx.py --quantize
    python scripts/export_layoutlm_onnx.py --quantize --pdf ..\\test_documents\\01_form16.pdf     (check on real pages)

Writes models/layoutlmv3/onnx/:
    model.onnx            same weights, run by ONNX Runtime (fp32)
    model.int8.onnx       with --quantize: weights stored as 8-bit integers (about 4x smaller, faster on CPU)
    export_report.json    label agreement with PyTorch, largest logit difference, time per 512-token window,
                          and "recommended": the file the server uses with LAYOUT_BACKEND=auto

A file is recommended only if it gives the same label as PyTorch for at least 99.9% (fp32) / 99% (int8) of the
tokens and is faster. Restart the server afterwards; /api/health shows which runtime is in use.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from transformers import AutoProcessor, LayoutLMv3ForTokenClassification  # noqa: E402

import config  # noqa: E402
from taxsync.ml.layout_extractor import IMG_SIZE, MAX_LEN, STRIDE  # noqa: E402
from taxsync.ocr.engine import layoutlm_boxes  # noqa: E402

INPUTS = ["input_ids", "attention_mask", "bbox", "pixel_values"]
FORM_WORDS = ("FORM NO. 16 Certificate under section 203 of the Income-tax Act 1961 for tax deducted at source "
              "on salary Name and address of the Employer ACME SOFTWARE PRIVATE LIMITED Bengaluru PAN of the "
              "Deductor AAACA1234B TAN of the Deductor BLRA12345C PAN of the Employee ABCPE1234F Assessment Year "
              "2026-27 Period with the Employer From 01-Apr-2025 To 31-Mar-2026 Summary of amount paid and tax "
              "deducted Quarter Q1 Q2 Q3 Q4 Receipt Numbers Amount paid 3,10,000.00 Tax deducted 22,500.00 "
              "deposited remitted Total Rs. BSR Code 0510308 Date 07-06-2025 Challan Serial 12345").split()


class Logits(torch.nn.Module):
    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, input_ids, attention_mask, bbox, pixel_values):
        return self.m(input_ids=input_ids, attention_mask=attention_mask, bbox=bbox, pixel_values=pixel_values).logits


def windows_from_words(proc, words, boxes, page_bgr):
    img = cv2.resize(page_bgr, (IMG_SIZE, IMG_SIZE), interpolation=cv2.INTER_AREA)
    pixel = proc.image_processor(images=Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), return_tensors="pt")["pixel_values"]
    enc = proc.tokenizer(words, boxes=boxes, truncation=True, max_length=MAX_LEN, stride=STRIDE, padding="max_length",
                         return_overflowing_tokens=True, return_tensors="pt")
    return [{"input_ids": enc["input_ids"][i:i + 1], "attention_mask": enc["attention_mask"][i:i + 1],
             "bbox": enc["bbox"][i:i + 1], "pixel_values": pixel} for i in range(enc["input_ids"].shape[0])]


def test_windows(proc, n, pdfs):
    """real pages (OCR, exactly like the server) when --pdf is given, otherwise form-like synthetic pages"""
    out = []
    if pdfs:
        from taxsync.ocr.engine import ocr_image
        from taxsync.ocr.pdf import load_pages
        for f in pdfs:
            for page in load_pages(Path(f).read_bytes(), str(f)):
                words = ocr_image(page)
                if words:
                    h, w = page.shape[:2]
                    out += windows_from_words(proc, [x["text"] for x in words], layoutlm_boxes(words, w, h), page)
    rng = np.random.default_rng(3)
    while len(out) < n:
        k = int(rng.integers(80, 400))
        words = [FORM_WORDS[i % len(FORM_WORDS)] for i in range(int(rng.integers(0, 50)), int(rng.integers(0, 50)) + k)]
        boxes, x, y = [], 40, 40
        for wd in words:
            wpx = 10 * len(wd) + 8
            if x + wpx > 960:
                x, y = 40, y + 22
            boxes.append([x, min(y, 980), x + wpx, min(y + 14, 995)])
            x += wpx + 8
        page = np.full((1100, 850, 3), 255, np.uint8)
        out += windows_from_words(proc, words, boxes, page)
    return out if pdfs else out[:n]


def timed(fn, wins, repeat=3):
    fn(wins[0])                                                          # warm-up
    times = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        for w in wins:
            fn(w)
        times.append((time.perf_counter() - t0) / len(wins))
    return round(statistics.median(times) * 1000, 1)


def compare(sess, wins, ref):
    agree = total = 0
    diff = 0.0
    for w, r in zip(wins, ref):
        out = sess.run(["logits"], {k: (w[k].numpy() if k != "pixel_values" else w[k].numpy().astype(np.float32))
                                    for k in INPUTS if k in {i.name for i in sess.get_inputs()}})[0]
        mask = w["attention_mask"].numpy().astype(bool)
        agree += int((out.argmax(-1)[mask] == r.argmax(-1)[mask]).sum())
        total += int(mask.sum())
        diff = max(diff, float(np.abs(out - r).max()))
    return round(agree / total, 5), round(diff, 5)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", default=str(config.LAYOUT_DIR))
    ap.add_argument("--out", help="default: <model>/onnx")
    ap.add_argument("--quantize", action="store_true", help="also write an int8 version")
    ap.add_argument("--check", type=int, default=20, help="windows used for the agreement and speed check")
    ap.add_argument("--pdf", nargs="*", default=[], help="real documents to check on (recommended)")
    ap.add_argument("--opset", type=int, default=17)
    a = ap.parse_args()

    import onnxruntime as ort
    out = Path(a.out or Path(a.model) / "onnx")
    out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(max(1, __import__("os").cpu_count() or 1))
    proc = AutoProcessor.from_pretrained(a.model, apply_ocr=False)
    net = Logits(LayoutLMv3ForTokenClassification.from_pretrained(a.model).eval())

    wins = test_windows(proc, a.check, a.pdf)
    print(f"checking on {len(wins)} window(s) of 512 tokens ({'real pages' if a.pdf else 'synthetic form pages'})")
    with torch.inference_mode():
        ref = [net(**w).numpy() for w in wins]
        t_torch = timed(lambda w: net(**w), wins)
    print(f"PyTorch          {t_torch:>7} ms / window")

    fp32 = out / "model.onnx"
    t0 = time.time()
    with torch.inference_mode():
        torch.onnx.export(net, tuple(wins[0][k] for k in INPUTS), str(fp32), input_names=INPUTS, output_names=["logits"],
                          dynamic_axes={k: {0: "batch"} for k in INPUTS + ["logits"]}, opset_version=a.opset,
                          dynamo=False)
    print(f"exported {fp32.name} in {time.time() - t0:.0f}s ({fp32.stat().st_size / 1e6:.0f} MB)")

    so = ort.SessionOptions()
    so.intra_op_num_threads = max(1, __import__("os").cpu_count() or 1)
    report = {"model": str(a.model), "windows": len(wins), "real_pages": bool(a.pdf),
              "torch_ms_per_window": t_torch, "files": {}}

    def check(path, min_agree):
        sess = ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])
        names = {i.name for i in sess.get_inputs()}
        agree, diff = compare(sess, wins, ref)
        ms = timed(lambda w: sess.run(["logits"], {k: (w[k].numpy() if k != "pixel_values" else w[k].numpy().astype(np.float32))
                                                   for k in INPUTS if k in names}), wins)
        ok = agree >= min_agree
        report["files"][path.name] = {"mb": round(path.stat().st_size / 1e6, 1), "label_agreement": agree,
                                      "max_logit_diff": diff, "ms_per_window": ms,
                                      "speedup": round(t_torch / ms, 2) if ms else None, "ok": ok}
        print(f"{path.name:<16} {ms:>7} ms / window   x{t_torch / ms:.2f}   same label {agree:.2%}   "
              f"max diff {diff:.4f}   {'OK' if ok else 'NOT OK'}")
        return ok, ms

    candidates = []
    ok, ms = check(fp32, 0.999)
    if ok:
        candidates.append((ms, fp32.name))
    if a.quantize:
        from onnxruntime.quantization import QuantType, quantize_dynamic
        int8 = out / "model.int8.onnx"
        quantize_dynamic(str(fp32), str(int8), weight_type=QuantType.QInt8, per_channel=True,
                         op_types_to_quantize=["MatMul"])            # the big matrix products; per channel = closer
        ok, ms = check(int8, 0.99)
        if ok:
            candidates.append((ms, int8.name))
    best = min(candidates) if candidates else None
    report["recommended"] = best[1] if best and best[0] < t_torch else None
    (out / "export_report.json").write_text(json.dumps(report, indent=1))
    print("recommended for LAYOUT_BACKEND=auto:", report["recommended"] or "PyTorch (ONNX was not faster or not equal)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
