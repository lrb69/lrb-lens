"""Finds where a clip cuts from one shot to the next.

A cut replaces the whole picture at once: the colours change everywhere, the change is
bigger than any nearby, and frames before and after it never look alike.
"""
import cv2
import numpy as np

SHORTEST = 6  # shots shorter than this are treated as flashes


def colours(frame):
    """A small summary of a frame: the colours in each quarter, and a tiny picture."""
    small = cv2.cvtColor(cv2.resize(frame, (256, 144), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB)
    quarters = []
    for y in (0, 72):
        for x in (0, 128):
            part = small[y:y + 72, x:x + 128]
            counts = cv2.calcHist([part], [0, 1, 2], None, [8, 8, 8], [0, 256, 64, 192, 64, 192])
            quarters.append(counts.ravel() / (72 * 128))
    return np.array(quarters), cv2.resize(small, (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)


def difference(a, b):
    """How different two frames look, and how much their least-changed quarter changed."""
    quarters = np.abs(a[0] - b[0]).sum(axis=1) / 2
    return quarters.mean() + np.abs(a[1] - b[1]).mean() / 40, quarters.min()


def find_cuts(looks):
    """The frame numbers where a new shot begins."""
    count = len(looks)
    change = np.zeros(count)
    everywhere = np.zeros(count)
    for i in range(1, count):
        change[i], everywhere[i] = difference(looks[i - 1], looks[i])

    cuts = []
    for i in range(SHORTEST, count - SHORTEST + 1):
        if change[i] < 0.65:
            continue
        nearby = max(change[max(1, i - 4):i].max(initial=0), change[i + 1:i + 5].max(initial=0), 0.01)
        stands_out = change[i] / nearby
        # A flash or passing object fails here, because the old picture comes back
        closest = min(difference(looks[a], looks[b])[0]
                      for a in range(max(0, i - 3), i) for b in range(i, min(count, i + 3))) / change[i]
        if closest < 0.85:
            continue
        clear = change[i] > 0.9 and stands_out > 1.1 and (stands_out > 1.4 or everywhere[i] > 0.4)
        dark = stands_out > 1.8  # dark scenes change less, but still far more than the frames around them
        busy = change[i] > 1.2 and stands_out > 0.85 and everywhere[i] > 0.55 and closest > 0.98
        if clear or dark or busy:
            cuts.append(i)

    kept = []
    for i in sorted(cuts, key=lambda i: -change[i]):  # strongest first
        if all(abs(i - other) >= SHORTEST for other in kept):
            kept.append(i)
    return sorted(kept)
