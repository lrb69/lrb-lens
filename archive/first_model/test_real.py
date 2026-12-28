"""Test your trained model on the real clips you labelled.

  python test_real.py                        every labelled clip
  python test_real.py clips/sots_034.mp4     only the clips you name
"""
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

from data import SIZE, make_dataset
from label import load_labels, read_frames
from train import CUTOFF, build_model, difference, to_tensor


def chosen_labels():
    # Keep only the clips named in the command, or all of them if none are named
    labels = load_labels()
    wanted = {Path(name).name for name in sys.argv[1:]}
    missing = wanted - {clip for clip, _ in labels}
    if missing:
        sys.exit(f"Not labelled yet: {', '.join(sorted(missing))}. Run label.py first.")
    return {k: v for k, v in labels.items() if not wanted or k[0] in wanted}


def load_pairs(labels):
    pairs, answers, places = [], [], []
    for clip in sorted({clip for clip, _ in labels}):
        path = Path("clips") / clip
        if not path.exists():
            print(f"Skipping {clip}: it is not in the clips folder")
            continue
        frames, _ = read_frames(path, height=480)
        # Same format as the training images: grey and 64 x 64
        small = [cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (SIZE, SIZE),
                            interpolation=cv2.INTER_AREA) for f in frames]
        for (name, i), label in sorted(labels.items()):
            if name == clip and label in ("new", "held"):
                pairs.append(np.stack([small[i - 1], small[i]]))
                answers.append(label == "new")
                places.append(f"{clip} frame {i}")
    return np.array(pairs), np.array(answers), places


def share(correct):
    return f"{correct.mean():.1%}" if len(correct) else "none"


def main():
    pairs, answers, places = load_pairs(chosen_labels())
    if not len(pairs):
        sys.exit("No labelled pairs found. Run label.py first.")

    model = build_model()
    model.load_state_dict(torch.load("archive/first_model/model.pt"))
    model.eval()
    with torch.no_grad():
        model_says_new = (torch.sigmoid(model(to_tensor(pairs)).squeeze(1)) > CUTOFF).numpy()

    # The same simple rule and cut-off as in train.py
    train_x, train_y, _ = make_dataset(8000)
    diff = difference(train_x)
    cutoff = max(np.unique(diff), key=lambda c: ((diff > c) == train_y).mean())
    rule_says_new = difference(pairs) > cutoff

    print("\nClips:", ", ".join(sorted({p.rsplit(" frame ", 1)[0] for p in places})))
    print(f"{len(answers)} real pairs: {answers.sum()} new, {(~answers).sum()} held\n")
    print(f"{'Accuracy':<20}{'All':>8}{'New drawings':>15}{'Held drawings':>15}")
    always = np.full(len(answers), answers.mean() >= 0.5)
    for name, says_new in [("Always same guess", always),
                           ("Simple subtraction", rule_says_new),
                           ("Your model", model_says_new)]:
        right = says_new == answers
        print(f"{name:<20}{share(right):>8}{share(right[answers]):>15}{share(right[~answers]):>15}")

    wrong = [p for p, bad in zip(places, model_says_new != answers) if bad]
    if wrong:
        print("\nFirst mistakes to look at:", *wrong[:8], sep="\n  ")


if __name__ == "__main__":
    main()
