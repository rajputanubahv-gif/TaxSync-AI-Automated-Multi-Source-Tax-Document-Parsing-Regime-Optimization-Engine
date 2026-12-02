"""CNN document classifier: page image -> bank_statement / form16 / form26as / other.

Input preparation is the same as the CNN training data (taxsync_cnn_v3):
first page, whole page squashed to 320x320 with cv2.INTER_AREA, RGB, float 0-255 (NOT divided by 255).
"""
import json

import config  # noqa: F401  (sets TF log level before tensorflow is imported)
import cv2
import numpy as np

from config import CNN_DIR

MIN_CONFIDENCE = 0.60          # below this the prediction is reported as "uncertain"


class DocClassifier:
    def __init__(self, model_dir=CNN_DIR):
        import keras

        from taxsync.ml.doc_preprocess import DocPreprocess  # noqa: F401  (registers the custom layer)

        meta = json.loads((model_dir / "classes.json").read_text(encoding="utf-8-sig"))
        self.classes = meta["classes"]
        self.size = tuple(meta["image_size"])              # (H, W) = (320, 320)
        self.model = keras.models.load_model(model_dir / meta["model_file"], compile=False)
        n_out = self.model.output_shape[-1]
        if n_out != len(self.classes):
            raise ValueError(f"model has {n_out} outputs but classes.json lists {len(self.classes)} classes")

    def prepare(self, page_bgr: np.ndarray) -> np.ndarray:
        h, w = self.size
        img = cv2.resize(page_bgr, (w, h), interpolation=cv2.INTER_AREA)
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype("float32")      # 0-255, no /255
        return img[None]                                                    # (1, 320, 320, 3)

    def classify(self, page_bgr: np.ndarray) -> dict:
        probs = self.model.predict(self.prepare(page_bgr), verbose=0)[0]
        probs = np.asarray(probs, dtype="float64")
        if probs.min() < 0 or abs(probs.sum() - 1) > 1e-3:                  # model returned logits
            probs = np.exp(probs - probs.max()); probs /= probs.sum()
        i = int(probs.argmax())
        conf = float(probs[i])
        return {
            "doc_type": self.classes[i],
            "confidence": round(conf, 4),
            "uncertain": conf < MIN_CONFIDENCE,
            "probs": {c: round(float(p), 4) for c, p in zip(self.classes, probs)},
        }
