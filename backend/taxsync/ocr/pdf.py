"""Turn an uploaded file (PDF / JPG / PNG) into page images (BGR numpy arrays).

PDF pages are rendered at RASTER_DPI, exactly like the training data.
Photos / scans are resized so the page width matches an A4 page at RASTER_DPI,
so Tesseract sees text at the same size as in training.
"""
from pathlib import Path

import cv2
import numpy as np
import pymupdf

import io

from PIL import Image

from config import ALLOWED_EXTENSIONS, MAX_IMAGE_PIXELS, MAX_PAGES, RASTER_DPI, TARGET_PAGE_WIDTH


class DocumentError(ValueError):
    """Raised for files we cannot read (wrong type, password protected, corrupt, empty)."""


def is_locked(data: bytes) -> bool:
    """True for a PDF that needs a password to open (26AS / AIS / bank statements from portals)."""
    try:
        return bool(pymupdf.open(stream=data, filetype="pdf").needs_pass)
    except Exception:
        return False


def unlock_pdf(data: bytes, password: str) -> bytes | None:
    """Password-protected PDF -> the same PDF without encryption, or None if the password is wrong.
    The password is used here once and never stored or logged; only the unlocked copy is kept (encrypted
    at rest by our own storage, like every upload)."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    if not doc.needs_pass:
        return data
    if not password or not doc.authenticate(password):
        return None
    out = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=1)
    doc.close()
    return out


def _pdf_pages(data: bytes, max_pages: int) -> list[np.ndarray]:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:
        raise DocumentError(f"PDF could not be opened: {e}") from e
    if doc.needs_pass:
        raise DocumentError("PDF is password protected. Upload it again with its password.")
    if doc.page_count == 0:
        raise DocumentError("PDF has no pages.")
    pages = []
    for page in doc.pages(0, min(doc.page_count, max_pages)):
        w_px, h_px = page.rect.width * RASTER_DPI / 72, page.rect.height * RASTER_DPI / 72
        if w_px * h_px > MAX_IMAGE_PIXELS:                 # a poster-sized page would eat all memory
            raise DocumentError("A page in this PDF is far larger than A4 and cannot be read.")
        pix = page.get_pixmap(dpi=RASTER_DPI, alpha=False)
        rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
        pages.append(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    doc.close()
    return pages


def _image_page(data: bytes) -> np.ndarray:
    try:
        w, h = Image.open(io.BytesIO(data)).size            # reads only the header
    except Exception as e:
        raise DocumentError("Image could not be read (corrupt or unsupported format).") from e
    if w * h > MAX_IMAGE_PIXELS:
        raise DocumentError(f"Image is too large ({w}x{h} pixels). Please upload a smaller photo or scan.")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise DocumentError("Image could not be read (corrupt or unsupported format).")
    h, w = img.shape[:2]
    if not 0.85 * TARGET_PAGE_WIDTH <= w <= 1.15 * TARGET_PAGE_WIDTH:
        scale = TARGET_PAGE_WIDTH / w
        interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
        img = cv2.resize(img, (TARGET_PAGE_WIDTH, round(h * scale)), interpolation=interp)
    return img


def load_pages(data: bytes, filename: str, max_pages: int = MAX_PAGES) -> list[np.ndarray]:
    """bytes of the uploaded file + its name -> list of BGR page images."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentError(f"Unsupported file type '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}")
    if not data:
        raise DocumentError("File is empty.")
    if ext == ".pdf":
        return _pdf_pages(data, max_pages)
    return [_image_page(data)]


def pdf_text_words(data: bytes, max_pages: int = MAX_PAGES, min_words: int = 30):
    """Words from the PDF's own text layer (digital PDFs), in the SAME pixel coordinates as the OCR at
    RASTER_DPI. One list per page, or None for a page without a usable text layer (scans).
    Only used by the rule-based Part B reader - the trained models always get OCR, like in training."""
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        return []
    scale = RASTER_DPI / 72.0
    out = []
    for page in doc.pages(0, min(doc.page_count, max_pages)):
        ws = page.get_text("words")                         # x0, y0, x1, y1, word, block, line, word_no
        if len(ws) < min_words:
            out.append(None)
            continue
        out.append([{"text": w[4], "box": [round(w[0] * scale), round(w[1] * scale), round(w[2] * scale),
                                          round(w[3] * scale)], "conf": 100.0} for w in ws])
    doc.close()
    return out
