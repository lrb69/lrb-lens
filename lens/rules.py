"""Decides new or held from the measurements, by comparing each frame with its neighbours."""
import numpy as np

from lens.measure import NAMES


def decide(m):
    changed = m[:, NAMES.index("over12")]
    n = len(changed)
    new = np.ones(n, bool)
    for i in range(n):
        v = changed[i]
        beside = [changed[j] for j in (i - 1, i + 1) if 0 <= j < n]
        near = changed[max(0, i - 2):i + 3].max()
        still = v < 0.6                                   # almost nothing changed
        dip = v < 30 and v < 0.6 * min(beside)            # a quiet frame between two busy ones
        quiet = v < 8 and v < 0.3 * near                  # part of a longer hold
        new[i] = not (still or dip or quiet)
    return new
