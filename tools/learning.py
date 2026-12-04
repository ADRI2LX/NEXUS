"""Deterministic offline supervised baseline for document classification.

Explicit train/test inputs, no automatic promotion or LLM weight changes.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
import os

MAX_DATASET_BYTES = 16 * 1024 * 1024
MAX_MODEL_BYTES = 32 * 1024 * 1024
MAX_RECORDS = 100_000
MAX_TEXT = 20_000
MAX_VOCAB = 20_000
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)

def tokens(text):
    return TOKEN.findall(text.casefold())[:4096]

def fingerprint(text):
    return hashlib.sha256(" ".join(tokens(text)).encode()).hexdigest()

def bounded_read(path, limit):
    with open(path, "rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError("file exceeds limit")
    return data

def load_dataset(path):
    data = bounded_read(path, MAX_DATASET_BYTES)
    rows = []
    seen = set()
    for number, line in enumerate(data.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f"invalid row {number}")
        text, label = row.get("text"), row.get("label")
        if not isinstance(text, str) or not 0 < len(text) <= MAX_TEXT or not tokens(text):
            raise ValueError(f"invalid text in row {number}")
        if not isinstance(label, str) or not label.strip() or len(label) > 100:
            raise ValueError(f"invalid label in row {number}")
        digest = fingerprint(text)
        if digest in seen:
            raise ValueError(f"duplicate normalized text in row {number}")
        seen.add(digest)
        rows.append((text, label))
        if len(rows) > MAX_RECORDS:
            raise ValueError("too many records")
    if not rows:
        raise ValueError("empty dataset")
    return rows, hashlib.sha256(data).hexdigest()

def train(rows):
    labels = Counter(label for _, label in rows)
    if not 2 <= len(labels) <= 128:
        raise ValueError("training requires 2–128 classes")
    frequencies = Counter()
    for text, _ in rows:
        frequencies.update(tokens(text))
    vocabulary = {t for t, _ in sorted(frequencies.items(), key=lambda x: (-x[1], x[0]))[:MAX_VOCAB]}
    counts = {label: Counter() for label in sorted(labels)}
    for text, label in rows:
        counts[label].update(t for t in tokens(text) if t in vocabulary)
    return {"format": "nexus-naive-bayes-v1", "documents": dict(sorted(labels.items())),
            "vocabulary": sorted(vocabulary), "counts": {k: dict(sorted(v.items())) for k, v in counts.items()}}

def predict(model, text):
    if model.get("format") != "nexus-naive-bayes-v1":
        raise ValueError("unsupported model format")
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise ValueError("invalid prediction text")
    vocab = set(model["vocabulary"])
    words = Counter(t for t in tokens(text) if t in vocab)
    docs = model["documents"]
    total = sum(docs.values())
    if not vocab or not docs or total <= 0:
        raise ValueError("invalid model")
    scores = {}
    for label in sorted(docs):
        counts = model["counts"][label]
        denom = sum(counts.values()) + len(vocab)
        scores[label] = math.log(docs[label] / total) + sum(
            n * math.log((counts.get(word, 0) + 1) / denom) for word, n in words.items()
        )
    best = max(scores, key=scores.get)
    return {"label": best, "known_tokens": sum(words.values()),
            "status": "prediction" if words else "insufficient_vocabulary"}

def evaluate(model, rows):
    labels = sorted(model["documents"])
    if set(label for _, label in rows) != set(labels):
        raise ValueError("test data must cover exactly the training classes")
    confusion = {label: {p: 0 for p in labels + ["__abstain__"]} for label in labels}
    if "__abstain__" in labels:
        raise ValueError("reserved label")
    for text, actual in rows:
        pred = predict(model, text)
        choice = pred["label"] if pred["status"] == "prediction" else "__abstain__"
        confusion[actual][choice] += 1
    correct = sum(confusion[label][label] for label in labels)
    recall = {label: confusion[label][label] / sum(confusion[label].values()) for label in labels}
    majority = max(labels, key=lambda label: model["documents"][label])
    return {"samples": len(rows), "accuracy": correct / len(rows),
            "balanced_accuracy": sum(recall.values()) / len(labels),
            "majority_baseline": sum(label == majority for _, label in rows) / len(rows),
            "abstained": sum(row["__abstain__"] for row in confusion.values()),
            "recall_by_class": recall, "confusion": confusion}

def train_and_evaluate(train_path, test_path):
    training, train_digest = load_dataset(train_path)
    testing, test_digest = load_dataset(test_path)
    if {fingerprint(text) for text, _ in training} & {fingerprint(text) for text, _ in testing}:
        raise ValueError("normalized train/test leakage")
    model = train(training)
    report = evaluate(model, testing)
    report.update({"training_sha256": train_digest, "test_sha256": test_digest,
                   "training_samples": len(training), "model_format": model["format"],
                   "status": "candidate_only", "limitations": "Exact normalized overlap checked; semantic leakage and real-world generalization not established."})
    return {"model": model, "evaluation": report}

def write_new(path, payload):
    path = Path(path)
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode()
    if len(data) > MAX_MODEL_BYTES:
        raise ValueError("model output too large")
    # Atomic no-overwrite publication on local filesystems supporting hard links.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fit = commands.add_parser("train")
    fit.add_argument("--train", required=True)
    fit.add_argument("--test", required=True)
    fit.add_argument("--output", required=True)
    infer = commands.add_parser("predict")
    infer.add_argument("--model", required=True)
    infer.add_argument("text")
    args = parser.parse_args()
    if args.command == "train":
        result = train_and_evaluate(args.train, args.test)
        write_new(args.output, result)
        print(json.dumps(result["evaluation"], indent=2, ensure_ascii=False))
    else:
        saved = json.loads(bounded_read(args.model, MAX_MODEL_BYTES))
        print(json.dumps(predict(saved["model"], args.text), ensure_ascii=False))

if __name__ == "__main__":
    main()
