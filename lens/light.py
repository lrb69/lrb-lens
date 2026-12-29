"""Runs Koma without PyTorch, so the live website can measure the clips that visitors upload.

PyTorch is only needed to train. The answers come from the numbers it learned, saved in two small files:

  models/koma.npz        for most scenes
  models/koma_fire.npz   for lots of fire, smoke or darkness. It also reads the outlines, from lens/lines.py
"""
from functools import cache
from pathlib import Path

import numpy as np

from lens.measure import NAMES

REACH = 4  # Koma looks at 4 pairs before and 4 pairs after, as in network.py
FILES = {False: Path("models/koma.npz"), True: Path("models/koma_fire.npz")}


@cache
def load(fire):
    with np.load(FILES[fire], allow_pickle=False) as saved:
        return {name: saved[name] for name in saved.files}


def windows(measured):
    """The same as in network.py: every pair with its neighbours, and how they compare."""
    x = np.log(np.maximum(measured, 0) + 0.03)
    count = len(x)
    near = [x[max(0, i - REACH):i + REACH + 1] for i in range(count)]
    quietest, busiest = np.array([n.min(0) for n in near]), np.array([n.max(0) for n in near])
    x = np.concatenate([x, x - quietest, busiest - x], axis=1)
    places = np.arange(count)[:, None] + np.arange(-REACH, REACH + 1)
    inside = ((places >= 0) & (places < count))[..., None]
    return np.concatenate([x[places.clip(0, count - 1)], inside], axis=2).astype(np.float32)


def look_across(x, weights, start):
    """One layer of Koma: slide over the pairs three at a time, and drop anything below zero."""
    x = np.pad(x, ((0, 0), (0, 0), (1, 1)))
    threes = np.lib.stride_tricks.sliding_window_view(x, 3, axis=2)
    return np.maximum(np.einsum("nclk,ock->nol", threes, weights, optimize=True) + start[None, :, None], 0)


def small_changes(measured):
    """A mouth that talks far from the camera is only a few pixels, too little for the networks to notice. But when
    98% of the picture is perfectly still and one tiny spot changes sharply, it can't be video noise."""
    still = measured[:, NAMES.index("p98")] < 1.3
    return still & (measured[:, NAMES.index("strongest")] > 3.5)


def decide(measured, fire=False, mouths=True):
    """True for every pair that is a new drawing. Five small networks vote, and the average wins."""
    model = load(fire)
    x = ((windows(measured) - model["middle"]) / model["spread"]).transpose(0, 2, 1)
    chances = []
    for n in range(int(model["networks"])):
        seen = look_across(x, model[f"{n}.0.weight"], model[f"{n}.0.bias"])
        seen = look_across(seen, model[f"{n}.2.weight"], model[f"{n}.2.bias"])
        score = seen.reshape(len(seen), -1) @ model[f"{n}.6.weight"][0] + model[f"{n}.6.bias"][0]
        chances.append(1 / (1 + np.exp(-score)))
    # If nothing rises above video noise, the drawing must be held
    frozen = (measured[:, NAMES.index("p99.7")] < 2.5) & (measured[:, NAMES.index("patch8")] == 0)
    new = (np.mean(chances, axis=0) > 0.5) & ~frozen
    return new | small_changes(measured) if mouths else new
