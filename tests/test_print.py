import io
import re
import unittest
import zlib
from itertools import combinations
from math import hypot

from PIL import Image

from dobble.images import process_image
from dobble.pdf import MM, _to_cmyk, render_pdf
from dobble.sheet import PAPERS, pack, plan_sheet
from dobble.store import SlotImage, State


class PackTests(unittest.TestCase):
    def test_cards_stay_on_the_page_and_keep_their_distance(self):
        for width, height in PAPERS.values():
            for diameter in (20, 33, 50, 85, 100, 140):
                for gap in (0, 2, 7.5):
                    with self.subTest(size=(width, height), diameter=diameter, gap=gap):
                        spots = pack(width, height, diameter, gap)
                        self.assertTrue(spots)
                        for x, y in spots:
                            self.assertGreaterEqual(min(x, y, width - x, height - y), diameter / 2 - 1e-3)
                        for (ax, ay), (bx, by) in combinations(spots, 2):
                            self.assertGreaterEqual(hypot(ax - bx, ay - by), diameter + gap - 1e-3)

    def test_never_worse_than_a_grid(self):
        for diameter in range(20, 145):
            grid = (210 // diameter) * (297 // diameter)
            self.assertGreaterEqual(len(pack(210, 297, diameter, 0)), grid)

    def test_staggered_rows_fit_more(self):
        self.assertEqual(len(pack(200, 187, 100, 0)), 3)  # a grid holds 2
        self.assertGreater(len(pack(297, 420, 50, 0)), 5 * 8)

    def test_exact_fit_and_too_large(self):
        self.assertEqual(len(pack(200, 300, 100, 0)), 6)
        self.assertEqual(pack(99, 300, 100, 0), [])


class PdfTests(unittest.TestCase):
    def make(self, back=False):
        out = io.BytesIO()
        Image.new("RGB", (300, 200), "red").save(out, "PNG")
        image = process_image(out.getvalue())
        kept = SlotImage(image.id, "a", image.width, image.height, image.reach)
        state = State(7, 3, (kept,), back=kept if back else None)
        settings = {"paper": "A4", "diameter": "8,5", "tolerance": "4", "margin": "5"}
        self.sheet = plan_sheet(settings)
        return render_pdf(state, {image.id: image.webp}, self.sheet)

    def test_file_index_is_right(self):
        pdf = self.make()
        xref = int(re.search(rb"startxref\n(\d+)", pdf)[1])
        self.assertTrue(pdf[xref:].startswith(b"xref"))
        for number, offset in enumerate(re.findall(rb"(\d{10}) 00000 n", pdf), 1):
            self.assertTrue(pdf[int(offset):].startswith(b"%d 0 obj" % number))

    def test_backs_mirror_the_fronts(self):
        pages = [
            zlib.decompress(stream).decode()
            for stream in re.findall(rb"<< /Filter /FlateDecode /Length.*?stream\n(.*?)\nendstream", self.make(back=True), re.S)
        ]
        self.assertEqual(len(pages), 4)  # 7 cards, 6 per sheet
        number = r"(-?[\d.]+)"
        # Where each circle starts: its right edge.
        cuts = re.findall(rf"^{number} {number} m .* S$", pages[2], re.M)
        backs = re.findall(rf"^q {number} {number} m .*/Back Do Q$", pages[3], re.M)
        self.assertEqual((len(cuts), len(backs)), (1, 1))
        radius = self.sheet.diameter / 2 * MM
        front, back = float(cuts[0][0]) - radius, float(backs[0][0]) - radius - 2 * MM
        self.assertAlmostEqual(front + back, 210 * MM, places=1)
        self.assertEqual(cuts[0][1], backs[0][1])

    def test_white_paper_gets_no_ink(self):
        for profile in (None, b"broken"):
            white = _to_cmyk(Image.new("RGB", (1, 1), "white"), profile)
            self.assertEqual((white.mode, white.getpixel((0, 0))), ("CMYK", (0, 0, 0, 0)))


if __name__ == "__main__":
    unittest.main()
