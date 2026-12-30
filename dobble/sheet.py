"""How cards are arranged on sheets of paper. All lengths are in millimeters."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import ceil, floor, sqrt

PAPERS = {  # portrait
    "A5": (148, 210),
    "A4": (210, 297),
    "A3": (297, 420),
    "A2": (420, 594),
    "A1": (594, 841),
    "B4": (250, 353),
    "B3": (353, 500),
    "SRA4": (225, 320),
    "SRA3": (320, 450),
}
CUSTOM = "custom"
MAX_BLEED = 3
EPSILON = 1e-6


class SheetError(ValueError):
    """The settings cannot be used; the message is shown to the user."""


@dataclass(frozen=True)
class Sheet:
    paper: str
    width: float
    height: float
    diameter: float
    tolerance: float  # free space between two cards, for cutting
    spots: tuple[tuple[float, float], ...]  # card centers, from the top left corner

    @property
    def bleed(self) -> float:
        """How far the back is printed past the cut. Neighbors never overlap."""
        return min(self.tolerance / 2, MAX_BLEED)

    def count(self, cards: int) -> int:
        return ceil(cards / len(self.spots))


def plan_sheet(form: Mapping[str, str]) -> Sheet:
    """Read the print settings and fit as many cards as possible on a sheet."""
    paper = form.get("paper", "A4")
    if paper == CUSTOM:
        # Always portrait, so that "flip on the long edge" is right for the backs.
        width, height = sorted(
            10 * _number(form, key, label, 5, 120, "cm")
            for key, label in (("width", "Paper width"), ("height", "Paper height"))
        )
    elif paper in PAPERS:
        width, height = PAPERS[paper]
    else:
        raise SheetError("Choose a paper size.")
    diameter = 10 * _number(form, "diameter", "Card diameter", 2, 30, "cm")
    tolerance = _number(form, "tolerance", "Cutting tolerance", 0, 20, "mm")
    margin = _number(form, "margin", "Page margin", 0, 50, "mm")
    spots = pack(width - 2 * margin, height - 2 * margin, diameter, tolerance)
    if not spots:
        raise SheetError("A card this large doesn't fit on this paper.")
    spots = tuple((x + margin, y + margin) for x, y in spots)
    return Sheet(paper, width, height, diameter, tolerance, spots)


def _number(form, key: str, label: str, low: float, high: float, unit: str) -> float:
    try:
        value = float(form.get(key, "").replace(",", "."))
    except ValueError:
        value = float("nan")
    if not low <= value <= high:  # also refuses nan
        raise SheetError(f"{label} must be between {low} and {high} {unit}.")
    return value


def pack(width: float, height: float, diameter: float, gap: float) -> list[tuple[float, float]]:
    """Centers of as many circles as possible, `gap` apart, centered in the area.

    Tries a plain grid, then staggered rows, which nest into each other, each both along
    the width and along the height. The plain grid wins ties: it is easier to cut.
    """
    if min(width, height) < diameter - EPSILON:
        return []
    # From here on, only centers matter: they need `pitch` between them.
    w, h, pitch = max(0, width - diameter), max(0, height - diameter), diameter + gap
    upright = _arrangements(w, h, pitch)
    sideways = [[(y, x) for x, y in spots] for spots in _arrangements(h, w, pitch)]
    best = max([upright[0], *upright[1:], *sideways], key=len)
    xs, ys = [x for x, _ in best], [y for _, y in best]
    dx, dy = (width - min(xs) - max(xs)) / 2, (height - min(ys) - max(ys)) / 2
    return sorted(((x + dx, y + dy) for x, y in best), key=lambda s: (round(s[1], 3), s[0]))


def _arrangements(w: float, h: float, pitch: float) -> list[list[tuple[float, float]]]:
    fit = floor(w / pitch + EPSILON) + 1
    found = [_rows(h, pitch, [[i * pitch for i in range(fit)]])]
    # Rows of n and n - 1 cards, or of n and n, each shifted by half a step from the last.
    # Steps are stretched to the full width, which lets the rows move closer together.
    for n in range(1, fit + 1):
        for second, steps in ((n - 1, n - 1), (n, n - 0.5)):
            if not second:
                continue
            step = w / steps
            if n > 1 and step < pitch - EPSILON:
                continue
            shift = step / 2
            # Every other row is aligned again, so it must be a full pitch away.
            rise = max(pitch / 2, sqrt(max(0, pitch**2 - shift**2)))
            rows = [[i * step for i in range(n)], [shift + i * step for i in range(second)]]
            found.append(_rows(h, rise, rows))
    return found


def _rows(h: float, rise: float, pattern: list[list[float]]) -> list[tuple[float, float]]:
    count = floor(h / rise + EPSILON) + 1
    return [(x, r * rise) for r in range(count) for x in pattern[r % len(pattern)]]
