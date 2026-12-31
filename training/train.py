"""Train the network on your labelled clips:  python -m training.train

It first hides one clip at a time, trains on the rest and tests on the hidden clip.
Then it trains on all 7 clips and saves models/timing_model.pt. The version for fire is made by train_fire.py.
"""
import sys
from pathlib import Path

import numpy as np
import torch

from lens import rules
from lens.labels import TEST_CLIPS, load_labels
from lens.measure import measure
from lens.network import MODEL_FILE, predict, train_on, windows
from lens.video import read_frames

FIRE_CLIPS = ("ff_106.mp4",)  # only Koma for fire learned from this one, in train_fire.py


def load_clips():
    labels = load_labels()
    clips = []
    for name in sorted({clip for clip, _ in labels}):
        if name in TEST_CLIPS:
            print(f"Skipping {name}: kept for testing")
            continue
        if name in FIRE_CLIPS:
            print(f"Skipping {name}: only used for Koma for fire")
            continue
        path = Path("clips") / name
        mine = {i: v == "new" for (c, i), v in labels.items() if c == name and v in ("new", "held")}
        if not path.exists() or not mine:
            print(f"Skipping {name}: not in the clips folder, or no labels")
            continue
        print(f"Measuring {name}...", flush=True)
        measured = measure(read_frames(path)[0])
        pairs = np.array(sorted(mine)) - 1
        clips.append({"name": name, "x": windows(measured)[pairs], "rules": rules.decide(measured)[pairs],
                      "y": np.array([mine[i + 1] for i in pairs])})
    return clips


def main():
    clips = load_clips()
    if len(clips) < 2:
        sys.exit("You need at least 2 labelled clips in the clips folder.")

    print(f"\n{'Hidden clip':<18}{'Pairs':>6}{'Rules':>9}{'Network':>9}{'New':>9}{'Held':>9}")
    all_rules, all_network = [], []
    for hidden in clips:
        model = train_on([c for c in clips if c is not hidden])
        y = hidden["y"]
        right, by_rules = predict(model, hidden["x"]) == y, hidden["rules"] == y
        all_rules += by_rules.tolist()
        all_network += right.tolist()
        parts = [by_rules, right, right[y], right[~y]]
        print(f"{hidden['name']:<18}{len(y):>6}" +
              "".join(f"{p.mean():>9.1%}" if len(p) else f"{'-':>9}" for p in parts), flush=True)
    print(f"{'All together':<18}{len(all_network):>6}{np.mean(all_rules):>9.1%}{np.mean(all_network):>9.1%}")

    print("\nTraining the final network on every clip...")
    MODEL_FILE.parent.mkdir(exist_ok=True)
    torch.save(train_on(clips), MODEL_FILE)
    print(f"Saved {MODEL_FILE}")


if __name__ == "__main__":
    main()
