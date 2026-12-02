"""Step 1 check: libraries, Tesseract, model files."""
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]                     # C:\TaxSync-AI\backend
TESSERACT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
EXPECTED = {"tensorflow": "2.21.0", "keras": "3.13.2", "torch": "2.11.0",
            "transformers": "5.20.2", "spacy": "3.8.18"}
ok = True

print("python", sys.version.split()[0], "|", sys.executable)

print("\n--- ML libraries ---")
for name, want in EXPECTED.items():
    try:
        got = __import__(name).__version__
        flag = "OK" if got.startswith(want) else f"MISMATCH (want {want})"
    except Exception as e:
        got, flag = "-", f"IMPORT ERROR: {e}"
    ok &= flag == "OK"
    print(f"{name:14} {got:12} {flag}")

print("\n--- Other libraries ---")
for name in ["pytesseract", "fitz", "cv2", "PIL", "numpy", "india_tax_guru",
             "flask", "flask_cors", "sqlalchemy", "psycopg2", "reportlab"]:
    try:
        __import__(name)
        print(f"{name:14} OK")
    except Exception as e:
        ok = False
        print(f"{name:14} IMPORT ERROR: {e}")

print("\n--- Tesseract ---")
import pytesseract
pytesseract.pytesseract.tesseract_cmd = TESSERACT
try:
    print("tesseract     ", pytesseract.get_tesseract_version())
    print("languages     ", pytesseract.get_languages(config=""))
except Exception as e:
    ok = False
    print("tesseract      NOT FOUND:", e)

print("\n--- Model files ---")
files = {
    "cnn .keras":            "models/cnn/taxsync_cnn_sharpen_contrast_v3_phase2.keras",
    "cnn classes.json":      "models/cnn/classes.json",
    "layoutlmv3 config":     "models/layoutlmv3/config.json",
    "layoutlmv3 weights":    "models/layoutlmv3/model.safetensors",
    "layoutlmv3 processor":  "models/layoutlmv3/processor_config.json",
    "layoutlmv3 tokenizer":  "models/layoutlmv3/tokenizer.json",
    "spacy meta.json":       "models/spacy_ner/meta.json",
    "spacy ner/":            "models/spacy_ner/ner",
}
for label, rel in files.items():
    p = BASE / rel
    exists = p.exists()
    ok &= exists
    size = f"{p.stat().st_size / 1e6:8.1f} MB" if exists and p.is_file() else ""
    print(f"{label:22} {'OK' if exists else 'MISSING -> ' + str(p)} {size}")

print("\n--- Quick model sanity ---")
try:
    cfg = json.loads((BASE / "models/layoutlmv3/config.json").read_text(encoding="utf-8"))
    n = len(cfg.get("id2label", {}))
    print(f"layoutlmv3 labels      {n} {'OK' if n == 67 else '(expected 67)'}")
    ok &= n == 67
except Exception as e:
    ok = False
    print("layoutlmv3 config      ERROR:", e)

try:
    import spacy
    nlp = spacy.load(BASE / "models/spacy_ner")
    labels = nlp.get_pipe("ner").labels
    print(f"spacy ner labels       {len(labels)} OK  (pipes: {nlp.pipe_names})")
except Exception as e:
    ok = False
    print("spacy load             ERROR:", e)

try:
    classes = json.loads((BASE / "models/cnn/classes.json").read_text(encoding="utf-8-sig"))["classes"]
    print(f"cnn classes            {classes}")
except Exception as e:
    ok = False
    print("cnn classes.json       ERROR:", e)

print("\n" + ("STEP 1 PASSED" if ok else "STEP 1: kuch fix karna hai (upar dekho)"))
