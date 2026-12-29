"""Check the AI's labels without seeing its answers:  python -m training.review

It shows every pair the AI wasn't sure about, a random 10% of the rest, and 30 random pairs from the test
clip the AI labelled. The keys are the same as in
training/label.py. Your answers are saved next to the AI's in data/ai_labels.csv. Run it again to carry on.
"""
import csv
import random
import sys
from pathlib import Path

import cv2

from lens.video import read_frames
from training.label import KEYS, ask

FILE = Path("data/ai_labels.csv")
TEST_CLIP = "mha_021.mp4"  # Koma is never trained on this one, so it gets a closer check
COLUMNS = ["clip", "frame", "label", "unsure", "yours"]


def load():
    with FILE.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def save(rows):
    with FILE.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def to_check(rows):
    """The unsure pairs, and the same random others every time, kept in clip order."""
    sure = [i for i, row in enumerate(rows) if row["label"] in ("new", "held") and not row["unsure"]]
    test = [i for i in sure if rows[i]["clip"] == TEST_CLIP]
    others = [i for i in sure if rows[i]["clip"] != TEST_CLIP]
    picked = {*random.Random(7).sample(others, round(len(others) / 10)), *random.Random(7).sample(test, min(30, len(test)))}
    return [row for i, row in enumerate(rows) if row["unsure"] or i in picked]


def results(checked):
    training = [r for r in checked if r["clip"] != TEST_CLIP]
    for name, group in (("Random pairs", [r for r in training if not r["unsure"]]),
                        ("Unsure pairs", [r for r in training if r["unsure"]]),
                        ("Test clip", [r for r in checked if r["clip"] == TEST_CLIP])):
        answered = [r for r in group if r["yours"] in ("new", "held")]
        same = sum(r["yours"] == r["label"] for r in answered)
        if answered:
            print(f"{name}: you agreed on {same} of {len(answered)} ({same / len(answered):.0%})")


def main():
    if not FILE.exists():
        sys.exit(f"No file found at: {FILE}")
    rows = load()
    checked = to_check(rows)
    at = next((i for i, row in enumerate(checked) if not row["yours"]), len(checked))
    clip, frames = None, []
    while at < len(checked):
        row = checked[at]
        if row["clip"] != clip:
            clip = row["clip"]
            found = next(Path("clips").rglob(clip), None)
            if not found:
                sys.exit(f"{clip} is not in the clips folder")
            frames, _ = read_frames(found)
        key = ask(frames, int(row["frame"]), f"{at + 1}/{len(checked)}  N new  H held  C cut  S skip  B back  Q quit")
        if key == "q":
            break
        if key == "b":
            at = max(0, at - 1)
            continue
        row["yours"] = KEYS[key]
        save(rows)
        at += 1
    cv2.destroyAllWindows()
    left = sum(not row["yours"] for row in checked)
    print(f"{left} pairs left. Run this again to carry on." if left else "All checked!")
    if not left:
        results(checked)


if __name__ == "__main__":
    main()
