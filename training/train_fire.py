"""Train the version of Koma for fire, smoke and darkness:  python -m training.train_fire

It learns from 21 clips: the 7 that Koma learned from, and 14 more with a lot of fire, smoke and dark scenes.
Besides Koma's 14 numbers it reads 8 more, from lens/lines.py, about the outlines and the parts that aren't
fire-coloured. Then it tests both versions on 7 clips that neither has learned from, and saves models/koma_fire.npz.

The labels are in data/labels.csv, data/ai_labels.csv (made by an AI) and data/test_labels.csv.
"""
import sys
from pathlib import Path

import numpy as np

from lens import light, lines
from lens.labels import TEST_CLIPS, load_labels
from lens.measure import NAMES, measure
from lens.network import train_on, windows
from lens.video import read_frames
from training.export import save_light

AI_LABELS, TEST_LABELS = Path("data/ai_labels.csv"), Path("data/test_labels.csv")
LINE_NAMES = ["fire", "calm12", "calm25", "lines12", "lines25", "blocks", "blocks_calm", "line_share"]
# The AI wasn't sure about these. It first said "new", and they were changed to "held" before training
CHANGED = {("berserk_266.mp4", frame): "held" for frame in (139, 142, 145, 148)}


def training_labels():
    """Every label it learns from. Pairs that the AI wasn't sure about are left out."""
    by_ai = load_labels(AI_LABELS)
    unsure = {pair for pair, note in load_labels(AI_LABELS, "unsure").items() if note}
    labels = load_labels() | {pair: label for pair, label in by_ai.items() if pair not in unsure} | CHANGED
    return {pair: label for pair, label in labels.items() if pair[0] not in TEST_CLIPS}


def test_labels():
    newer = load_labels(TEST_LABELS)
    done = {clip for clip, _ in newer}
    older = {pair: label for pair, label in load_labels().items() if pair[0] in TEST_CLIPS and pair[0] not in done}
    return older | newer


def measure_all(path):
    """Koma's 14 measurements and the 8 extra ones, side by side."""
    frames = read_frames(path)[0]
    ready = [lines.prepare(frame) for frame in frames]
    extra = [lines.compare(before, after) for before, after in zip(ready, ready[1:])]
    return np.concatenate([measure(frames), np.array(extra)], axis=1)


def load_clips(labels):
    clips = []
    for name in sorted({clip for clip, _ in labels}):
        answers = {frame: label == "new" for (clip, frame), label in labels.items()
                   if clip == name and label in ("new", "held")}
        path = next(Path("clips").rglob(name), None)
        if path is None or not answers:
            print(f"Skipping {name}: not in the clips folder, or no labels")
            continue
        print(f"Measuring {name}...", flush=True)
        measured, pairs = measure_all(path), np.array(sorted(answers)) - 1
        clips.append({"name": name, "measured": measured, "pairs": pairs, "x": windows(measured)[pairs],
                      "y": np.array([answers[pair + 1] for pair in pairs])})
    return clips


def compare(clips):
    """Both versions on the test clips, without the rule for small, faraway mouths."""
    print(f"\n{'Test clip':<18}{'Pairs':>6}{'Koma':>9}{'For fire':>10}")
    total = np.zeros(3, int)
    for clip in clips:
        y, pairs = clip["y"], clip["pairs"]
        normal = light.decide(clip["measured"][:, :len(NAMES)].astype(np.float32), mouths=False)[pairs]
        fire = light.decide(clip["measured"], fire=True, mouths=False)[pairs]
        row = np.array([len(y), (normal == y).sum(), (fire == y).sum()])
        total += row
        print(f"{clip['name']:<18}{row[0]:>6}{row[1]:>9}{row[2]:>10}")
    print(f"{'All together':<18}{total[0]:>6}{total[1] / total[0]:>9.1%}{total[2] / total[0]:>10.1%}")


def main():
    clips = load_clips(training_labels())
    if len(clips) < 2:
        sys.exit("You need at least 2 labelled clips in the clips folder.")
    print(f"\nTraining on {sum(len(clip['y']) for clip in clips):,} pairs from {len(clips)} clips. "
          "This takes a few minutes...", flush=True)
    model = train_on(clips) | {"names": NAMES + LINE_NAMES}
    save_light(model, light.FILES[True])
    light.load.cache_clear()
    print(f"Saved {light.FILES[True]}")
    compare(load_clips(test_labels()))


if __name__ == "__main__":
    main()
