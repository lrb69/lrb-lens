"""Loads and saves the answers you gave by hand."""
import csv
from pathlib import Path

LABELS = Path("data/labels.csv")

# No version of Koma learns from these, so they can show how well it does on clips it hasn't seen
TEST_CLIPS = ("new_fight.mp4", "test_calm.mp4", "test_demonslayer.mp4", "test_fight.mp4",
              "mha_021.mp4", "mha_038.mp4", "akira_171.mp4", "calm_1.mp4")


def load_labels(file=LABELS, column="label"):
    if not file.exists():
        return {}
    with file.open(newline="", encoding="utf-8-sig") as f:
        return {(r["clip"], int(r["frame"])): r[column] for r in csv.DictReader(f)}


def save_labels(labels):
    LABELS.parent.mkdir(exist_ok=True)
    with LABELS.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["clip", "frame", "label"])
        for (clip, frame), label in sorted(labels.items()):
            writer.writerow([clip, frame, label])
