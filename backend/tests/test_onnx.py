"""LayoutLMv3 on ONNX Runtime: export script, same labels as PyTorch, backend choice and fallback (tiny model)."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("onnxruntime")
pytest.importorskip("onnx")

from taxsync.ml.layout_extractor import LayoutExtractor, pick_onnx  # noqa: E402
from tiny_models import make_layoutlm  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    d = make_layoutlm(tmp_path_factory.mktemp("lm") / "layoutlmv3")
    r = subprocess.run([sys.executable, "scripts/export_layoutlm_onnx.py", "--model", str(d), "--quantize", "--check", "3"],
                       cwd=BACKEND, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return d


def _page():
    words, x, y = [], 40, 40
    for i, t in enumerate(("FORM NO. 16 PAN of the Employee ABCPE1234F TAN BLRA12345C Employer ACME LTD " * 30).split()):
        if x > 1500:
            x, y = 40, y + 30
        words.append({"text": t, "box": [x, y, x + 14 * len(t), y + 20], "conf": 95, "line": (0, 0, y)})
        x += 14 * len(t) + 12
    return np.full((2339, 1654, 3), 255, np.uint8), words


def test_export_report_and_same_labels(exported):
    rep = json.loads((exported / "onnx" / "export_report.json").read_text())
    assert rep["files"]["model.onnx"]["label_agreement"] >= 0.999 and rep["files"]["model.onnx"]["ok"]
    assert (exported / "onnx" / "model.int8.onnx").exists()
    page, words = _page()
    torch_ex = LayoutExtractor(exported, backend="torch")
    onnx_ex = LayoutExtractor(exported, backend="onnx")
    assert torch_ex.backend == "torch" and onnx_ex.backend == "onnx (model.onnx)" and onnx_ex.model is None
    a, b = torch_ex.predict_words(page, words), onnx_ex.predict_words(page, words)
    assert len(words) > 512 // 4                                      # several overlapping windows
    assert [x[0] for x in a] == [x[0] for x in b]
    assert max(abs(x[1] - y[1]) for x, y in zip(a, b)) < 1e-3


def test_auto_follows_the_report_and_falls_back(exported, tmp_path):
    rep = json.loads((exported / "onnx" / "export_report.json").read_text())
    picked = pick_onnx(exported, "auto")
    assert (picked.name if picked else None) == rep["recommended"]
    assert pick_onnx(exported, "torch") is None
    bad = make_layoutlm(tmp_path / "bad")
    (bad / "onnx").mkdir()
    (bad / "onnx" / "model.onnx").write_bytes(b"not a model")
    ex = LayoutExtractor(bad, backend="onnx")                         # broken file: PyTorch is used
    assert ex.backend == "torch" and ex.model is not None
