import unittest
from collections import Counter

from dobble import DobbleError, find_violations, generate_deck, symbols_needed
from dobble.deck import DIFFERENCE_SETS


def make(per_card, seed=1, cards=None):
    return generate_deck(range(symbols_needed(per_card)), per_card, seed, cards)


class RuleTests(unittest.TestCase):
    def test_every_pair_of_cards_shares_exactly_one_symbol(self):
        # Counted here by hand rather than with find_violations, as a second opinion.
        for per_card in DIFFERENCE_SETS:
            for seed in range(20):
                with self.subTest(per_card=per_card, seed=seed):
                    cards = make(per_card, seed).cards
                    for i in range(len(cards)):
                        for j in range(i):
                            shared = [s for s in cards[i] if s in cards[j]]
                            self.assertEqual(len(shared), 1, f"cards {j} and {i}: {shared}")

    def test_full_deck_shape(self):
        for per_card in DIFFERENCE_SETS:
            with self.subTest(per_card=per_card):
                cards = make(per_card).cards
                self.assertEqual(len(cards), per_card * (per_card - 1) + 1)
                self.assertTrue(all(len(set(c)) == len(c) == per_card for c in cards))
                uses = Counter(s for card in cards for s in card)
                self.assertEqual(set(uses.values()), {per_card})
                self.assertEqual(len(uses), len(cards))

    def test_partial_deck_is_valid(self):
        deck = make(8, cards=55)  # the size of the retail game
        self.assertEqual(len(deck.cards), 55)
        self.assertEqual(find_violations(deck.cards), [])

    def test_match_returns_the_shared_symbol(self):
        deck = make(4)
        symbol = deck.match(0, 5)
        self.assertIn(symbol, deck.cards[0])
        self.assertIn(symbol, deck.cards[5])
        with self.assertRaises(DobbleError):
            deck.match(2, 2)


class SeedTests(unittest.TestCase):
    def test_same_seed_same_deck(self):
        self.assertEqual(make(8, seed=42), make(8, seed=42))

    def test_different_seeds_differ(self):
        self.assertEqual(len({make(8, seed=s).cards for s in range(50)}), 50)

    def test_known_seed_never_changes(self):
        # If this fails, old seeds no longer reproduce old decks.
        self.assertEqual(make(3, seed=42).cards, GOLDEN)


class CheckerTests(unittest.TestCase):
    """The checker itself must catch broken decks."""

    def test_accepts_valid(self):
        self.assertEqual(find_violations(["ab", "ac", "bc"]), [])

    def test_reports_no_match(self):
        self.assertIn("share 0", find_violations(["ab", "cd"])[0])

    def test_reports_two_matches(self):
        self.assertIn("share 2", find_violations(["abc", "abd"])[0])

    def test_reports_repeated_symbol(self):
        self.assertIn("repeats", find_violations(["aab", "acd"])[0])


class InputTests(unittest.TestCase):
    def test_rejects_bad_input(self):
        cases = {
            "impossible size": (range(43), 7, 1, None),
            "too few symbols": (range(56), 8, 1, None),
            "too many symbols": (range(58), 8, 1, None),
            "duplicate symbols": ([0, 0, 1, 2, 3, 4, 5], 3, 1, None),
            "too many cards": (range(7), 3, 1, 8),
            "too few cards": (range(7), 3, 1, 1),
            "negative seed": (range(7), 3, -1, None),
            "string seed": (range(7), 3, "1", None),
        }
        for name, args in cases.items():
            with self.subTest(name), self.assertRaises(DobbleError):
                generate_deck(*args)


GOLDEN = ((3, 4, 2), (1, 4, 5), (0, 5, 2), (6, 3, 5), (1, 6, 2), (1, 3, 0), (6, 4, 0))

if __name__ == "__main__":
    unittest.main()
