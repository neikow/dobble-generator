"""Deck logic: which symbols go on which card. Knows nothing about images.

A deck with k symbols per card uses N = k*(k-1) + 1 symbols and has up to N cards.
It is built from a "perfect difference set": k numbers whose pairwise differences
(mod N) hit every value 1..N-1 exactly once. Card i is that set shifted by i:

    card i = {(i + d) % N for d in differences}

Cards i and j share a symbol when i + d1 == j + d2 (mod N), i.e. d2 - d1 == i - j.
Exactly one (d1, d2) pair satisfies that, so they share exactly one symbol.
"""

import random
from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from itertools import combinations

from .rng import shuffled

# symbols per card -> perfect difference set.
# 7 and 11 are absent because no such full deck exists (no projective plane of
# order 6 or 10), not because we forgot them.
DIFFERENCE_SETS = {
    3: (0, 1, 3),
    4: (0, 1, 3, 9),
    5: (0, 1, 4, 14, 16),
    6: (0, 1, 3, 8, 12, 18),
    8: (0, 1, 3, 13, 32, 36, 43, 52),
    9: (0, 1, 3, 7, 15, 31, 36, 54, 63),
    10: (0, 1, 3, 9, 27, 49, 56, 61, 77, 81),
}


class DobbleError(ValueError):
    """The requested deck cannot be built."""


@dataclass(frozen=True)
class Deck:
    seed: int
    symbols_per_card: int
    cards: tuple[tuple[Hashable, ...], ...]

    def match(self, a: int, b: int) -> Hashable:
        """The one symbol shared by cards a and b (0-based indexes)."""
        if a == b:
            raise DobbleError("pick two different cards")
        (symbol,) = set(self.cards[a]) & set(self.cards[b])
        return symbol


def symbols_needed(symbols_per_card: int) -> int:
    """How many distinct symbols (also the maximum number of cards) a deck needs."""
    if symbols_per_card not in DIFFERENCE_SETS:
        supported = ", ".join(map(str, DIFFERENCE_SETS))
        raise DobbleError(
            f"{symbols_per_card} symbols per card is not supported (choose from {supported})"
        )
    return symbols_per_card * (symbols_per_card - 1) + 1


def generate_deck(
    symbols: Sequence[Hashable],
    symbols_per_card: int,
    seed: int,
    card_count: int | None = None,
) -> Deck:
    """Build a deck. The same arguments always produce the same deck.

    Symbols can be any hashable values; the web app uses slot numbers.
    Their order matters for reproducibility.
    """
    # Random() treats -1 like 1 and seeds strings differently, so be strict.
    if type(seed) is not int or seed < 0:
        raise DobbleError("seed must be a non-negative integer")
    total = symbols_needed(symbols_per_card)
    if len(symbols) != total:
        raise DobbleError(
            f"{symbols_per_card} symbols per card needs exactly {total} symbols, got {len(symbols)}"
        )
    if len(set(symbols)) != total:
        raise DobbleError("symbols must all be different")
    if card_count is None:
        card_count = total
    if not 2 <= card_count <= total:
        raise DobbleError(f"card count must be between 2 and {total}, got {card_count}")

    rng = random.Random(seed)
    pool = shuffled(symbols, rng)
    cards = [
        shuffled([pool[(i + d) % total] for d in DIFFERENCE_SETS[symbols_per_card]], rng)
        for i in range(total)
    ]
    # Any subset of a valid deck is valid, so trimming after the shuffle is safe.
    cards = shuffled(cards, rng)[:card_count]

    violations = find_violations(cards)
    if violations:
        raise AssertionError(f"invalid deck, please report seed={seed}: {violations[0]}")
    return Deck(seed, symbols_per_card, tuple(map(tuple, cards)))


def find_violations(cards: Sequence[Sequence[Hashable]]) -> list[str]:
    """Check the rules by brute force, independently of how the deck was built."""
    problems = [
        f"card {i} repeats a symbol: {list(card)}"
        for i, card in enumerate(cards)
        if len(set(card)) != len(card)
    ]
    for (i, a), (j, b) in combinations(enumerate(cards), 2):
        shared = set(a) & set(b)
        if len(shared) != 1:
            problems.append(
                f"cards {i} and {j} share {len(shared)} symbols: {sorted(shared, key=str)}"
            )
    return problems
