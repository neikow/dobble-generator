"""Seeded shuffling that gives the same result on every Python version.

Python only guarantees that Random.random() is stable across versions for a given
integer seed; shuffle() and sample() may change. Seeds are our bug reports, so
everything random goes through random() only.
"""

import random


def shuffled(items, rng: random.Random) -> list:
    """Return a shuffled copy (Fisher-Yates)."""
    result = list(items)
    for i in range(len(result) - 1, 0, -1):
        j = int(rng.random() * (i + 1))
        result[i], result[j] = result[j], result[i]
    return result
