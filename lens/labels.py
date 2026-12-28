"""Loads and saves the answers you gave by hand."""
import csv
from pathlib import Path

LABELS = Path("data/labels.csv")


def load_labels():
    if not LABELS.exists():
        return {}
    with LABELS.open(newline="", encoding="utf-8-sig") as f:
        return {(r["clip"], int(r["frame"])): r["label"] for r in csv.DictReader(f)}


def save_labels(labels):
    LABELS.parent.mkdir(exist_ok=True)
    with LABELS.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["clip", "frame", "label"])
        for (clip, frame), label in sorted(labels.items()):
            writer.writerow([clip, frame, label])
