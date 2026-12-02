"""Fine-tune the spaCy NER model on exported correction samples.

    python scripts/export_training_data.py --mask
    python scripts/retrain_spacy.py --data training_data/2026-10-30 --base-data path/to/original/train.spacy

--base-data  the ORIGINAL training set (DocBin .spacy or JSONL like spacy/train.jsonl). Strongly recommended:
             training only on a few corrections makes the model forget what it knew ("catastrophic forgetting");
             mixing the old data in (rehearsal) prevents that.

A new model is written to models/spacy_ner_retrained_<date> - the running model is never overwritten.
It is saved only if it is not worse on the held-out samples (use --force to save anyway). To use it, stop the
server, rename models/spacy_ner to spacy_ner_old and the new folder to spacy_ner, start the server.
"""
import argparse
import json
import random
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import spacy  # noqa: E402
from spacy.tokens import DocBin  # noqa: E402
from spacy.training import Example  # noqa: E402
from spacy.util import compounding, minibatch  # noqa: E402

import config  # noqa: E402


def load_rows(path):
    path = Path(path)
    if path.is_dir():
        path = path / "spacy" / "train.jsonl"
    if path.suffix == ".spacy":
        nlp = spacy.blank("en")
        return [{"text": d.text, "entities": [[e.start_char, e.end_char, e.label_] for e in d.ents]}
                for d in DocBin().from_disk(path).get_docs(nlp.vocab)]
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def examples(nlp, rows):
    out = []
    for r in rows:
        doc = nlp.make_doc(r["text"])
        spans = [doc.char_span(a, b, label=lab, alignment_mode="expand") for a, b, lab in r["entities"]]
        ents = {"entities": [(s.start_char, s.end_char, s.label_) for s in spans if s is not None]}
        try:
            out.append(Example.from_dict(doc, ents))
        except ValueError:
            continue
    return out


def score(nlp, exs):
    s = nlp.evaluate(exs)
    return {"p": round(s["ents_p"] or 0, 4), "r": round(s["ents_r"] or 0, 4), "f": round(s["ents_f"] or 0, 4),
            "per_type": {k: round(v["f"], 3) for k, v in (s.get("ents_per_type") or {}).items()}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", required=True, help="folder written by export_training_data.py (or a .jsonl)")
    ap.add_argument("--base-data", help="original training data (.spacy or .jsonl) mixed in to avoid forgetting")
    ap.add_argument("--model", default=str(config.SPACY_DIR))
    ap.add_argument("--out", default=str(config.MODELS_DIR / f"spacy_ner_retrained_{date.today():%Y%m%d}"))
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--dev", type=float, default=0.2, help="share of the new samples held out for checking")
    ap.add_argument("--base-ratio", type=float, default=3.0, help="old examples per new example in each epoch")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--force", action="store_true", help="save even if the held-out score got worse")
    a = ap.parse_args()

    rng = random.Random(a.seed)
    nlp = spacy.load(a.model)
    new = load_rows(a.data)
    if not new:
        sys.exit("no samples in " + a.data)
    rng.shuffle(new)
    n_dev = max(1, int(len(new) * a.dev)) if len(new) >= 5 else 0
    dev_rows, train_rows = new[:n_dev], new[n_dev:]
    base = load_rows(a.base_data) if a.base_data else []
    if not base:
        print("WARNING: no --base-data: training only on corrections can make the model forget; "
              "using fewer epochs (max 5)")
        a.epochs = min(a.epochs, 5)
    dev = examples(nlp, dev_rows or train_rows)
    if not dev_rows:
        print("WARNING: fewer than 5 samples - the score below is measured on the training samples themselves")

    ner = nlp.get_pipe("ner")
    for r in new + base:
        for _, _, lab in r["entities"]:
            if lab not in ner.labels:
                ner.add_label(lab)
    before = score(nlp, dev)
    print(f"before: P {before['p']:.3f}  R {before['r']:.3f}  F {before['f']:.3f}")

    train_new = examples(nlp, train_rows)
    base_ex = examples(nlp, base)
    with nlp.select_pipes(enable=["ner"]):
        sgd = nlp.resume_training()
        for ep in range(a.epochs):
            k = min(len(base_ex), int(len(train_new) * a.base_ratio)) if base_ex else 0
            batch_set = train_new + rng.sample(base_ex, k)
            rng.shuffle(batch_set)
            losses = {}
            for batch in minibatch(batch_set, size=compounding(4.0, 32.0, 1.001)):
                nlp.update(batch, drop=0.2, sgd=sgd, losses=losses)
            print(f"epoch {ep + 1:>2}/{a.epochs}  loss {losses.get('ner', 0):.2f}")

    after = score(nlp, dev)
    print(f"after:  P {after['p']:.3f}  R {after['r']:.3f}  F {after['f']:.3f}")
    if after["f"] + 0.01 < before["f"] and not a.force:
        print("NOT saved: the held-out score got worse (add more samples or --base-data, or use --force)")
        return 2
    nlp.to_disk(a.out)
    (Path(a.out) / "retrain_report.json").write_text(json.dumps(
        {"from": a.model, "new_samples": len(new), "dev_samples": len(dev_rows), "base_examples": len(base),
         "epochs": a.epochs, "before": before, "after": after}, indent=1))
    print("saved ->", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
