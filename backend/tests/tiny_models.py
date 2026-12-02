"""Tiny, randomly initialised stand-ins for the real models, built offline in a second.
They have the same classes, files and input/output shapes as the trained models, so the retraining, ONNX export
and inference code can be tested without the real weights (and without internet)."""
from pathlib import Path

LABELS = ["O", "B-EMPLOYEE_PAN", "I-EMPLOYEE_PAN", "B-EMPLOYER_NAME", "I-EMPLOYER_NAME", "B-TAN", "I-TAN"]


def _byte_vocab():
    """byte-level BPE vocabulary of single characters (GPT-2 byte -> unicode table), no merges"""
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    cs, n = bs[:], 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    vocab = {"<s>": 0, "<pad>": 1, "</s>": 2, "<unk>": 3}
    for c in cs:
        vocab.setdefault(chr(c), len(vocab))
    vocab["<mask>"] = len(vocab)
    return vocab


def make_layoutlm(path):
    from transformers import (LayoutLMv3Config, LayoutLMv3ForTokenClassification, LayoutLMv3ImageProcessor,
                              LayoutLMv3Processor, LayoutLMv3TokenizerFast)
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    vocab = _byte_vocab()
    tok = LayoutLMv3TokenizerFast(vocab=vocab, merges=[], add_prefix_space=True)
    proc = LayoutLMv3Processor(image_processor=LayoutLMv3ImageProcessor(apply_ocr=False), tokenizer=tok)
    proc.save_pretrained(path)
    cfg = LayoutLMv3Config(vocab_size=len(vocab), hidden_size=32, num_hidden_layers=2, num_attention_heads=2,
                           intermediate_size=64, max_position_embeddings=514, max_2d_position_embeddings=1024,
                           coordinate_size=6, shape_size=4,       # 4*6 + 2*4 = hidden_size
                           input_size=224, patch_size=16,
                           num_labels=len(LABELS), id2label=dict(enumerate(LABELS)),
                           label2id={k: i for i, k in enumerate(LABELS)})
    LayoutLMv3ForTokenClassification(cfg).save_pretrained(path)
    return path


def make_spacy(path):
    import spacy
    from spacy.training import Example
    path = Path(path)
    nlp = spacy.blank("en")
    ner = nlp.add_pipe("ner")
    for lab in ("EMPLOYEE_PAN", "EMPLOYER_NAME", "TAN"):
        ner.add_label(lab)
    doc = nlp.make_doc("Employee PAN ABCPE1234F")
    nlp.initialize(lambda: [Example.from_dict(doc, {"entities": [(13, 23, "EMPLOYEE_PAN")]})])
    nlp.to_disk(path)
    return path
