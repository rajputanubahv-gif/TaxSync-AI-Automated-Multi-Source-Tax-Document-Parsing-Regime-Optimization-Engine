"""spaCy NER field extractor (backup extractor).

The text is built from the OCR words exactly like the spaCy training data:
words on the same line joined with a space, new line -> newline (taxsync.ocr.engine.page_text).
Entities are mapped back to OCR word indices, so spaCy spans have the same shape as LayoutLMv3 spans.
spaCy NER gives no probabilities, so 'conf' is None.
"""
import spacy

from config import SPACY_DIR
from taxsync.ocr.engine import page_text


class NerExtractor:
    def __init__(self, model_dir=SPACY_DIR):
        self.nlp = spacy.load(model_dir)

    def extract(self, words, page_no=0):
        text, offsets = page_text(words)
        doc = self.nlp(text)
        spans = []
        for ent in doc.ents:
            idx = [i for i, (s, e) in enumerate(offsets) if s < ent.end_char and e > ent.start_char]
            if not idx:
                continue
            ws = [words[i] for i in idx]
            spans.append({
                "field": ent.label_,
                "text": " ".join(w["text"] for w in ws),
                "conf": None,
                "page": page_no,
                "box": [min(w["box"][0] for w in ws), min(w["box"][1] for w in ws),
                        max(w["box"][2] for w in ws), max(w["box"][3] for w in ws)],
                "line": list(ws[0]["line"]),
                "word_idx": idx,
                "source": "spacy",
            })
        return spans
