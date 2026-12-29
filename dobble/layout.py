"""Where symbols sit on a round card: random sizes and positions, never overlapping."""

import random
from dataclasses import dataclass

from .rng import shuffled

GAP = 0.03
ATTEMPTS = 300


@dataclass(frozen=True)
class Spot:
    """A symbol's circle, on a card of radius 1 centered at (0, 0)."""

    x: float
    y: float
    radius: float
    rotation: float  # degrees; for images


def layout_card(count: int, seed: int, card_index: int) -> list[Spot]:
    """Place `count` circles. Depends only on its arguments, not on other cards."""
    rng = random.Random(seed * 1000 + card_index)
    scale = 0.9 / count**0.5
    while True:
        spots = _try_layout(count, scale, rng)
        if spots:
            return spots
        scale *= 0.97  # too crowded: shrink everything a little and start over


def _try_layout(count: int, scale: float, rng: random.Random) -> list[Spot] | None:
    radii = sorted((scale * (0.65 + 0.35 * rng.random()) for _ in range(count)), reverse=True)
    spots: list[Spot] = []
    for radius in radii:
        for _ in range(ATTEMPTS):
            x, y = rng.random() * 2 - 1, rng.random() * 2 - 1
            reach = 1 - GAP - radius
            if reach > 0 and x * x + y * y <= reach * reach and all(
                (x - s.x) ** 2 + (y - s.y) ** 2 >= (radius + s.radius + GAP) ** 2 for s in spots
            ):
                spots.append(Spot(x, y, radius, rng.random() * 360))
                break
        else:
            return None
    return shuffled(spots, rng)  # so size doesn't follow symbol order
