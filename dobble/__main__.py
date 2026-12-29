"""Print a deck as text, for debugging a seed: python3 -m dobble --seed 42"""

import argparse

from .deck import DIFFERENCE_SETS, DobbleError, generate_deck, symbols_needed


def main() -> None:
    parser = argparse.ArgumentParser(prog="dobble", description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--per-card", type=int, default=8, choices=DIFFERENCE_SETS)
    args = parser.parse_args()
    try:
        deck = generate_deck(range(symbols_needed(args.per_card)), args.per_card, args.seed)
    except DobbleError as error:
        parser.error(str(error))
    for i, card in enumerate(deck.cards):
        print(f"card {i:>2}: " + " ".join(f"{symbol:>2}" for symbol in card))


if __name__ == "__main__":
    main()
