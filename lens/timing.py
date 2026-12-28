"""Turns new/held answers into animation timing: ones, twos, threes and holds."""
import sys

import numpy as np

from lens import MODEL_FILE, rules
from lens.measure import measure
from lens.shots import colours, find_cuts
from lens.video import Clip

NAMES = {1: "ones", 2: "twos", 3: "threes", 4: "fours"}
PIECE = 200  # measure this many frames at a time, to save memory


def timing_of(gap):
    return NAMES.get(gap, "hold")


def find_sections(new, frames):
    """Group drawings that are held for the same time, such as a run on twos."""
    starts = [0] + [i + 1 for i, is_new in enumerate(new) if is_new] + [frames]
    sections = []
    for a, b in zip(starts, starts[1:]):
        name = timing_of(b - a)
        if sections and sections[-1]["timing"] == name and name != "hold":
            sections[-1]["end_frame"] = b - 1
            sections[-1]["drawings"] += 1
        else:
            sections.append({"timing": name, "start_frame": a, "end_frame": b - 1, "drawings": 1})
    return sections


def look_through(clip):
    """Go through the clip once, measuring every pair and summarising every frame."""
    measured, looks, piece = [], [], []
    for frame in clip:
        looks.append(colours(frame))
        piece.append(frame)
        if len(piece) == PIECE:
            measured.append(measure(piece))
            piece = piece[-1:]  # the next piece starts from this frame
    if len(piece) > 1:
        measured.append(measure(piece))
    if len(looks) < 2:
        sys.exit(f"Could not read a video from: {clip.path}")
    return np.concatenate(measured), looks


def analyze(path, use_rules=False):
    """Everything we know about a clip, ready to save or share with other tools."""
    clip = Clip(path)
    measured, looks = look_through(clip)
    use_network = MODEL_FILE.exists() and not use_rules
    if use_network:
        from lens.network import decide_with_model  # PyTorch is big, so load it only when it's needed
        new = decide_with_model(measured)
    else:
        new = rules.decide(measured)
    new = np.array(new, bool)
    cuts = find_cuts(looks)
    new[[c - 1 for c in cuts]] = True  # a new shot always starts with a new drawing
    return {
        "clip": path.name, "fps": round(clip.fps, 3), "frames": len(looks),
        "decided_by": "network" if use_network else "rules",
        "new_drawings": [i + 1 for i, is_new in enumerate(new) if is_new],
        "sections": find_sections(new, len(looks)),
        "shot_starts": [0] + cuts, "notes": clip.notes,
    }
