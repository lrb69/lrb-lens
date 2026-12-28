"""Double-check only your most doubtful labels:  python check_labels.py clips/fight1.mp4

It picks 12 pairs you called NEW where almost nothing changed, and 12 you called HELD
where a lot changed. It doesn't use your model, and it hides your old answer so that
you decide fresh. The keys are the same as in label.py.
"""
import random
import sys
from pathlib import Path

import cv2
import numpy as np

from data import SIZE
from label import KEYS, ask, load_labels, read_frames, save_labels
from train import line_up

EACH = 12


def amount_changed(first, second):
    # The strongest change left after undoing any camera move, ignoring tiny specks
    a, b = (cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (SIZE, SIZE),
                       interpolation=cv2.INTER_AREA) for f in (first, second))
    diff = line_up(a, b).astype(np.float32) - a
    inside = cv2.blur(np.abs(diff - np.median(diff)), (5, 5))[12:-12, 6:-6]
    return inside.max()


def main():
    if len(sys.argv) != 2 or not Path(sys.argv[1]).exists():
        sys.exit(__doc__)
    path = Path(sys.argv[1])
    frames, _ = read_frames(path, height=480)
    labels = load_labels()
    mine = {i: v for (clip, i), v in labels.items() if clip == path.name and i < len(frames)}
    score = {i: amount_changed(frames[i - 1], frames[i]) for i, v in mine.items() if v in ("new", "held")}
    new = sorted((i for i in score if mine[i] == "new"), key=score.get)[:EACH]
    held = sorted((i for i in score if mine[i] == "held"), key=score.get, reverse=True)[:EACH]
    doubtful = new + held
    random.Random(0).shuffle(doubtful)

    n = 0
    while n < len(doubtful):
        i = doubtful[n]
        key = ask(frames, i, f"Check {n + 1}/{len(doubtful)}  N new  H held  C cut  S skip  B back  Q quit")
        if key == "q":
            break
        if key == "b":
            n = max(0, n - 1)
            continue
        labels[(path.name, i)] = KEYS[key]
        save_labels(labels)
        n += 1
    cv2.destroyAllWindows()

    changed = [i for i in sorted(doubtful) if labels[(path.name, i)] != mine[i]]
    print(f"Checked {n} of {len(doubtful)}. Changed {len(changed)} labels.")
    for i in changed:
        print(f"  frame {i}: {mine[i]} -> {labels[(path.name, i)]}")


if __name__ == "__main__":
    main()
