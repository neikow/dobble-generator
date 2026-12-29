import unittest
from itertools import combinations
from math import hypot

from dobble import symbols_needed
from dobble.colors import make_palette
from dobble.deck import DIFFERENCE_SETS
from dobble.layout import layout_card


class PaletteTests(unittest.TestCase):
    def test_colors_are_distinct(self):
        for per_card in DIFFERENCE_SETS:
            count = symbols_needed(per_card)
            self.assertEqual(len(set(make_palette(count))), count)


class LayoutTests(unittest.TestCase):
    def test_symbols_stay_on_card_and_never_overlap(self):
        for per_card in DIFFERENCE_SETS:
            for index in range(30):
                with self.subTest(per_card=per_card, index=index):
                    spots = layout_card(per_card, 7, index)
                    self.assertEqual(len(spots), per_card)
                    for s in spots:
                        self.assertLess(hypot(s.x, s.y) + s.radius, 1)
                    for a, b in combinations(spots, 2):
                        self.assertGreater(hypot(a.x - b.x, a.y - b.y), a.radius + b.radius)

    def test_layout_is_reproducible(self):
        self.assertEqual(layout_card(8, 42, 3), layout_card(8, 42, 3))
        self.assertNotEqual(layout_card(8, 42, 3), layout_card(8, 42, 4))


if __name__ == "__main__":
    unittest.main()
