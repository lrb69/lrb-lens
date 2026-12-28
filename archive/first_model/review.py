"""See your model's most confident mistakes:  python review.py
To see only some clips, name them:  python review.py clips/sots_034.mp4
Saves mistakes.png. Each row shows frame 1, frame 2, and what changed (bright = changed).
"""
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

from label import read_frames
from test_real import chosen_labels, load_pairs
from train import CUTOFF, build_model, to_tensor

EACH = 4        # how many mistakes of each kind to show
WIDTH = 330


def main():
    pairs, answers, places = load_pairs(chosen_labels())
    if not len(pairs):
        sys.exit("No labelled pairs found. Run label.py first.")

    model = build_model()
    model.load_state_dict(torch.load("archive/first_model/model.pt"))
    model.eval()
    with torch.no_grad():
        chance_new = torch.sigmoid(model(to_tensor(pairs)).squeeze(1)).numpy()

    # Mistakes of both kinds, most confident first
    missed = [i for i in np.argsort(chance_new) if answers[i] and chance_new[i] <= CUTOFF]
    false_alarms = [i for i in np.argsort(-chance_new) if not answers[i] and chance_new[i] > CUTOFF]
    print(f"You said NEW, model said HELD: {len(missed)}")
    print(f"You said HELD, model said NEW: {len(false_alarms)}")

    videos, rows = {}, []
    for i in missed[:EACH] + false_alarms[:EACH]:
        clip, number = places[i].rsplit(" frame ", 1)
        if clip not in videos:
            videos[clip], _ = read_frames(Path("clips") / clip, height=480)
        a, b = videos[clip][int(number) - 1], videos[clip][int(number)]
        height = round(a.shape[0] * WIDTH / a.shape[1])
        a, b = (cv2.resize(f, (WIDTH, height), interpolation=cv2.INTER_AREA) for f in (a, b))
        change = cv2.convertScaleAbs(cv2.absdiff(a, b), alpha=4)
        title = np.zeros((26, WIDTH * 3, 3), np.uint8)
        you = "NEW" if answers[i] else "HELD"
        said = "HELD" if answers[i] else "NEW"
        text = f"{places[i]}   you: {you}   model: {said} (chance new: {chance_new[i]:.0%})"
        cv2.putText(title, text, (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        rows += [title, np.hstack([a, b, change])]
    if not rows:
        sys.exit("No mistakes to show.")
    cv2.imwrite("mistakes.png", np.vstack(rows))
    print("Saved mistakes.png")


if __name__ == "__main__":
    main()
