"""Test your saved network on labelled clips it has never been trained on.

  python -m training.score clips/anime2_fight.mp4 clips/anime3_calm.mp4
"""
import sys
from pathlib import Path

import numpy as np

from lens import rules
from lens.labels import load_labels
from lens.measure import measure
from lens.network import MODEL_FILE, decide_with_model
from lens.video import read_frames


def main():
    paths = [Path(a) for a in sys.argv[1:]]
    if not paths or not all(p.exists() for p in paths):
        sys.exit(__doc__)
    if not MODEL_FILE.exists():
        sys.exit("No trained network found. Run training/train.py first.")
    labels = load_labels()

    results, mistakes = [], []
    for path in paths:
        mine = {i: v == "new" for (c, i), v in labels.items() if c == path.name and v in ("new", "held")}
        if not mine:
            sys.exit(f"{path.name} has no labels yet. Run training/label.py first.")
        print(f"Measuring {path.name}...", flush=True)
        measured = measure(read_frames(path)[0])
        pairs = np.array(sorted(mine))
        y = np.array([mine[i] for i in pairs])
        network = decide_with_model(measured)[pairs - 1]
        results.append((path.name, y, rules.decide(measured)[pairs - 1], network))
        for kind, wrong in (("missed new", y & ~network), ("false new", ~y & network)):
            if wrong.any():
                mistakes.append(f"  {path.name}, {kind}: {', '.join(map(str, pairs[wrong]))}")

    if len(results) > 1:
        results.append(("All together", *(np.concatenate([r[k] for r in results]) for k in (1, 2, 3))))

    def share(right):
        return f"{right.mean():>9.1%}" if len(right) else f"{'-':>9}"

    print(f"\n{'Clip':<20}{'Pairs':>6}{'Guess':>9}{'Rules':>9}{'Network':>9}{'New':>9}{'Held':>9}")
    for name, y, by_rules, network in results:
        guess = max(y.mean(), 1 - y.mean())  # always giving the most common answer
        right = network == y
        print(f"{name:<20}{len(y):>6}{guess:>9.1%}" + share(by_rules == y) + share(right)
              + share(right[y]) + share(right[~y]))
    if mistakes:
        print("\nWhere the network was wrong:", *mistakes, sep="\n")


if __name__ == "__main__":
    main()
