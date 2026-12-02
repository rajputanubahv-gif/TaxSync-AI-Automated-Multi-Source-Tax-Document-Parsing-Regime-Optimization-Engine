"""3-pass Tesseract OCR - SAME logic as the dataset builder (taxsync_synth/ocr_engine.py).
Do not change the OCR logic here without rebuilding the training data.

  pass 1: table borders erased   (Tesseract drops table text when thick grid lines are present)
  pass 2: untouched grayscale    (only adds words where pass 1 found nothing / was much less confident)
  pass 3: every dark header row OCR'd on its own (white text on coloured cells)
Output: words in reading order, each {"text", "box" [x0,y0,x1,y1] pixels, "conf", "line"}.
"""
import cv2
import numpy as np
import pytesseract
from pytesseract import Output

from config import OCR_CONFIG, OCR_LANG, TESSERACT_CMD

pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD


def remove_table_lines(gray):
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 15)
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (45, 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 45))
    lines = cv2.bitwise_or(cv2.morphologyEx(bw, cv2.MORPH_OPEN, hk), cv2.morphologyEx(bw, cv2.MORPH_OPEN, vk))
    lines = cv2.dilate(lines, np.ones((3, 3), np.uint8))
    out = gray.copy()
    out[lines > 0] = 255
    return out


def _run(gray):
    d = pytesseract.image_to_data(gray, lang=OCR_LANG, config=OCR_CONFIG, output_type=Output.DICT)
    words = []
    for i, t in enumerate(d["text"]):
        t = (t or "").strip()
        if not t:
            continue
        try:
            conf = float(d["conf"][i])
        except Exception:
            conf = -1.0
        x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
        words.append({"text": t, "box": [x, y, x + w, y + h], "conf": conf})
    return words


def _center_in(b, g):
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return g[0] <= cx <= g[2] and g[1] <= cy <= g[3]


def _reading_order(words):
    """Group words into lines by vertical position, then sort left-to-right inside each line."""
    if not words:
        return words
    ws = sorted(words, key=lambda w: (w["box"][1] + w["box"][3]) / 2)
    lines, cur, cur_cy = [], [], None
    for w in ws:
        cy = (w["box"][1] + w["box"][3]) / 2
        h = max(8, w["box"][3] - w["box"][1])
        if cur and abs(cy - cur_cy) > 0.6 * h:
            lines.append(cur)
            cur = []
        cur.append(w)
        cur_cy = sum((x["box"][1] + x["box"][3]) / 2 for x in cur) / len(cur)
    if cur:
        lines.append(cur)
    out = []
    for li, ln in enumerate(lines):
        for w in sorted(ln, key=lambda x: x["box"][0]):
            w["line"] = (0, 0, li)
            out.append(w)
    return out


def _band_rows(gray):
    """y-ranges of rows that contain solid dark blocks (coloured header cells)."""
    raw = (gray < 110).astype(np.uint8)
    mask = cv2.morphologyEx(raw * 255, cv2.MORPH_CLOSE, np.ones((3, 9), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    rows = []
    for i in range(1, n):
        x, y, w, h, _a = stats[i]
        if w >= 60 and 14 <= h <= 90 and raw[y:y + h, x:x + w].mean() > 0.60:
            rows.append([y, y + h])
    rows.sort()
    merged = []
    for y0, y1 in rows:
        if merged and y0 <= merged[-1][1] + 4:
            merged[-1][1] = max(merged[-1][1], y1)
        else:
            merged.append([y0, y1])
    return merged


def _merge(base, new_words):
    """add words where base has nothing; where base has junk and the new word is clearly more confident, replace."""
    base = list(base)
    for w in new_words:
        if w["conf"] < 50:
            continue
        over = [q for q in base if _center_in(w["box"], q["box"]) or _center_in(q["box"], w["box"])]
        if not over:
            base.append(w)
        elif w["conf"] > max(q["conf"] for q in over) + 10:
            base = [q for q in base if q not in over]
            base.append(w)
    return base


def ocr_image(img_bgr):
    """img_bgr: page image rendered at RASTER_DPI. Returns words with pixel boxes, confidence and a line id."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    words = _run(remove_table_lines(gray))              # pass 1: table borders erased
    words = _merge(words, _run(gray))                   # pass 2: untouched page
    H = gray.shape[0]
    for y0, y1 in _band_rows(gray):                     # pass 3: every header row with dark cells, OCR'd on its own
        a, b = max(0, y0 - 8), min(H, y1 + 8)
        strip = _run(gray[a:b])
        for w in strip:
            w["box"][1] += a
            w["box"][3] += a
        words = _merge(words, strip)
    return _reading_order(words)


# ---------------------------------------------------------------- backend helpers

def ocr_pages(pages):
    """list of BGR page images -> list of {"page", "width", "height", "words"}."""
    out = []
    for i, img in enumerate(pages):
        h, w = img.shape[:2]
        out.append({"page": i, "width": w, "height": h, "words": ocr_image(img)})
    return out


def layoutlm_boxes(words, width, height):
    """pixel boxes -> 0..1000 boxes, exactly as in the LayoutLMv3 training data."""
    clip = lambda v: max(0, min(1000, int(v)))
    return [[clip(1000 * w["box"][0] / width), clip(1000 * w["box"][1] / height),
             clip(1000 * w["box"][2] / width), clip(1000 * w["box"][3] / height)] for w in words]


def page_text(words):
    """words -> text for spaCy: same line = space, new line = newline (same as the spaCy training data).
    Also returns each word's (start, end) character offsets in that text."""
    text, offsets, prev = "", [], None
    for w in words:
        if prev is not None:
            text += "\n" if tuple(w["line"]) != prev else " "
        s = len(text)
        text += w["text"]
        offsets.append((s, len(text)))
        prev = tuple(w["line"])
    return text, offsets
