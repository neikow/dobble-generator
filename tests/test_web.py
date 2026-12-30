import io
import re
import tempfile
import time
import unittest
import unittest.mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

from dobble import generate_deck
from dobble.images import ImageError, process_image
from dobble.web import MAX_FAILURES, create_app


def picture(color="red", size=(40, 40), fmt="PNG", **save):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt, **save)
    return out.getvalue()


class WebCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = folder.name
        self.app = create_app("secret", self.data)
        self.client = self.app.test_client()

    def login(self):
        self.assertEqual(self.client.post("/login", data={"password": "secret"}).status_code, 302)

    def upload(self, data, name="a.png", **fields):
        return self.client.post("/images", data={"image": (io.BytesIO(data), name), **fields})

    def idea(self, slot, text):
        return self.client.post(f"/ideas/{slot}", data={"idea": text})

    def page(self, path="/"):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return response.text

    def drawn(self):
        """Symbol numbers on each card, as read from the page."""
        cards = re.findall(r'<button class="card".*?</button>', self.page("/cards"), re.S)
        return tuple(tuple(map(int, re.findall(r'data-symbol="(\d+)"', c))) for c in cards)


class LoginTests(WebCase):
    def test_everything_needs_the_password(self):
        for path in ("/", "/cards", "/cards.pdf", "/print", "/events", "/images/abc"):
            response = self.client.get(path)
            self.assertEqual((response.status_code, response.location), (302, "/login"))
        for path in ("/deck", "/back", "/back/delete", "/images", "/images/abc/delete", "/ideas/0", "/swap", "/move", "/categories", "/categories/delete", "/logout"):
            self.assertEqual(self.client.post(path).status_code, 401)

    def test_wrong_password(self):
        self.assertEqual(self.client.post("/login", data={"password": "nope"}).status_code, 401)
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_guessing_is_blocked(self):
        for _ in range(MAX_FAILURES):
            self.client.post("/login", data={"password": "nope"})
        self.assertEqual(self.client.post("/login", data={"password": "secret"}).status_code, 429)

    def test_guessing_blocks_only_that_address(self):
        for _ in range(MAX_FAILURES):
            self.client.post("/login", data={"password": "x"}, headers={"X-Forwarded-For": "1.2.3.4"})
        for address, status in (("1.2.3.4", 429), ("5.6.7.8", 302)):
            response = self.client.post(
                "/login", data={"password": "secret"}, headers={"X-Forwarded-For": address}
            )
            self.assertEqual(response.status_code, status)

    def test_health_check_is_public(self):
        self.assertEqual(self.client.get("/healthz").text, "ok")

    def test_logout(self):
        self.login()
        self.client.post("/logout")
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_session_survives_restart_but_not_password_change(self):
        self.login()
        cookie = self.client.get_cookie("dobble").value
        for password, status in (("secret", 200), ("changed", 302)):
            client = create_app(password, self.data).test_client()
            client.set_cookie("dobble", cookie)
            self.assertEqual(client.get("/").status_code, status)

    def test_cookie_is_https_only_behind_https_proxy(self):
        for proto, secure in (("https", True), ("http", False)):
            response = self.app.test_client().post(
                "/login", data={"password": "secret"}, headers={"X-Forwarded-Proto": proto}
            )
            self.assertEqual("Secure" in response.headers["Set-Cookie"], secure)

    def test_other_sites_cannot_post(self):
        self.login()
        response = self.client.post("/deck", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)

    def test_refuses_to_start_without_password(self):
        with unittest.mock.patch.dict("os.environ", clear=True), self.assertRaises(RuntimeError):
            create_app(data_dir=self.data)


class DeckTests(WebCase):
    def setUp(self):
        super().setUp()
        self.login()

    def test_page_shows_exactly_the_deck_for_the_seed(self):
        self.client.post("/deck", data={"seed": 7, "per_card": 6})
        self.assertEqual(self.drawn(), generate_deck(range(31), 6, 7).cards)

    def test_random_seed(self):
        self.client.post("/deck", data={"seed": "", "per_card": 4, "random": 1})
        self.assertEqual(len(self.drawn()), 13)

    def test_rejects_bad_settings(self):
        for seed, per_card in ((-1, 8), ("x", 8), ("", 8), (10**9, 8), (1, 7), (1, "")):
            with self.subTest(seed=seed, per_card=per_card):
                response = self.client.post("/deck", data={"seed": seed, "per_card": per_card})
                self.assertEqual(response.status_code, 400)

    def test_images_do_not_reshuffle_the_deck(self):
        before = self.drawn()
        self.assertEqual(self.upload(picture("red")).json, {"slot": 0})
        self.assertEqual(self.upload(picture("blue")).json, {"slot": 1})
        self.assertEqual(self.drawn(), before)
        self.assertEqual(self.page("/cards").count("<image "), 16)  # 2 images x 8 cards each

    def test_idea_is_kept_with_its_slot(self):
        self.assertEqual(self.idea(3, "  The Rome   trip ").json, {"idea": "The Rome trip"})
        self.client.post("/deck", data={"seed": 9, "per_card": 6})
        self.assertIn(">The Rome trip</textarea>", self.page())
        self.assertEqual(self.page("/cards").count('data-name="The Rome trip"'), 6)
        self.assertEqual(self.upload(picture(), slot=3).json, {"slot": 3})
        self.assertIn(">The Rome trip</textarea>", self.page())
        self.client.post(re.search(r"/images/\w+", self.page())[0] + "/delete")
        self.assertIn(">The Rome trip</textarea>", self.page())
        self.idea(3, "")
        self.assertNotIn("Rome", self.page())

    def test_bulk_upload_avoids_slots_with_ideas_while_it_can(self):
        self.client.post("/deck", data={"seed": 1, "per_card": 3})
        for slot in (0, 2):
            self.idea(slot, "someone")
        slots = [self.upload(picture((n, 0, 0))).json["slot"] for n in range(0, 80, 10)]
        self.assertEqual(slots, [1, 3, 4, 5, 6, 0, 2, 7])

    def test_occupied_slot_is_not_overwritten(self):
        self.upload(picture("red"), slot=5)
        self.assertEqual(self.upload(picture("blue"), slot=5).status_code, 400)

    def slots(self):
        """(image id, idea) of each slot, by number, as read from the page."""
        pattern = r'<li data-slot="\d+" data-image="(\w*)".*?<textarea.*?>(.*?)</textarea>'
        found = re.findall(pattern.replace(r"\d+", r"(\d+)", 1), self.page(), re.S)
        return [tuple(rest) for _, *rest in sorted(found, key=lambda slot: int(slot[0]))]

    def swap(self, a, b, **fields):
        images = {"a_image": self.slots()[a][0], "b_image": self.slots()[b][0]}
        return self.client.post("/swap", data={"a": a, "b": b, **images, **fields}).status_code

    def test_swap_moves_photo_and_idea_and_nothing_else(self):
        for slot in range(3):
            self.upload(picture((slot * 50, 0, 0)), slot=slot)
            self.idea(slot, f"idea {slot}")
        deck, before = self.drawn(), self.slots()
        self.assertEqual(self.swap(0, 2), 200)
        self.assertEqual(self.slots(), [before[2], before[1], before[0], *before[3:]])
        self.assertEqual(self.drawn(), deck)

    def test_swap_with_empty_slot(self):
        self.upload(picture())
        self.idea(0, "cat")
        photo = self.slots()[0]
        self.assertEqual(self.swap(0, 40), 200)
        self.assertEqual((self.slots()[0], self.slots()[40]), (("", ""), photo))
        self.assertEqual(self.swap(40, 0), 200)
        self.assertEqual((self.slots()[0], self.slots()[40]), (photo, ("", "")))

    def test_swap_from_an_outdated_page_is_refused(self):
        self.upload(picture())
        before = self.slots()
        self.assertEqual(self.swap(0, 1, a_image=""), 409)
        self.assertEqual(self.slots(), before)

    def test_swap_rejects_bad_slots(self):
        for a in (-1, 91, "x"):
            self.assertEqual(self.client.post("/swap", data={"a": a, "b": 0}).status_code, 400)

    def groups(self):
        """Slot numbers in each category, as read from the page."""
        parts = re.split(r'<div class="category" data-category="(.*?)">', self.page())[1:]
        return {
            name: [int(n) for n in re.findall(r'<li data-slot="(\d+)"', body)]
            for name, body in zip(parts[::2], parts[1::2], strict=True)
        }

    def move(self, slot, category, image=""):
        data = {"slot": slot, "category": category, "image": image}
        return self.client.post("/move", data=data).status_code

    def test_starts_with_example_categories(self):
        everything = list(range(57))
        self.assertEqual(self.groups(), {"Friends": [], "Family": [], "Random": [], "": everything})

    def test_create_category(self):
        for name in ("  Our   pets ", "our PETS", "friends"):
            self.client.post("/categories", data={"name": name})
        self.assertEqual(list(self.groups()), ["Friends", "Family", "Random", "Our pets", ""])
        self.assertEqual(self.client.post("/categories", data={"name": " "}).status_code, 400)

    def test_moving_keeps_number_photo_idea_and_cards(self):
        self.upload(picture(), slot=5)
        self.idea(5, "cat")
        deck, before = self.drawn(), self.slots()[5]
        self.assertEqual(self.move(5, "Family", before[0]), 200)
        self.assertEqual(self.groups()["Family"], [5])
        self.assertNotIn(5, self.groups()[""])
        self.assertIn(before, self.slots())
        self.assertEqual(self.drawn(), deck)
        self.assertEqual(self.move(5, "Random", before[0]), 200)
        self.assertEqual((self.groups()["Family"], self.groups()["Random"]), ([], [5]))
        self.assertEqual(self.move(5, "", before[0]), 200)
        self.assertEqual(sorted(self.groups()[""]), list(range(57)))

    def test_deleting_category_keeps_its_contents(self):
        self.upload(picture(), slot=5)
        self.idea(5, "cat")
        before = self.slots()
        self.move(5, "Family", before[5][0])
        self.client.post("/categories/delete", data={"name": "Family"})
        self.assertEqual(list(self.groups()), ["Friends", "Random", ""])
        self.assertEqual(self.slots(), before)

    def test_impossible_moves_are_refused(self):
        self.assertEqual(self.move(5, "Deleted meanwhile"), 409)
        self.assertEqual(self.move(5, "Family", "outdated"), 409)
        self.assertEqual(self.move(91, "Family"), 400)
        self.assertEqual(self.groups()["Family"], [])

    def test_bulk_upload_prefers_slots_without_category(self):
        self.move(0, "Family")
        self.assertEqual(self.upload(picture()).json, {"slot": 1})

    def test_all_categories_can_be_deleted(self):
        for name in ("Friends", "Family", "Random"):
            self.client.post("/categories/delete", data={"name": name})
        self.assertEqual(list(self.groups()), [""])

    def test_category_name_is_escaped(self):
        self.client.post("/categories", data={"name": '"><script>x'})
        self.assertNotIn("<script>x", self.page())

    def test_blank_slots_are_folded_away(self):
        self.idea(3, "cat")
        self.move(4, "Family")
        folded = [int(n) for n in re.findall(r'<li data-slot="(\d+)"', self.page().split("<details")[1])]
        self.assertEqual(folded, [n for n in range(57) if n not in (3, 4)])

    def test_progress(self):
        self.upload(picture(), slot=0)
        for slot in (0, 1, 2):
            self.idea(slot, "someone")
        self.assertIn("1 of 57 photos", self.page())
        self.assertIn("2 ideas waiting for a photo, 54 slots without an idea", self.page())

    def test_bad_slots(self):
        for slot in ("-1", "91", "x", ""):
            self.assertEqual(self.upload(picture(), slot=slot).status_code, 400)
        self.assertEqual(self.idea(91, "x").status_code, 404)

    def test_idea_is_escaped_and_survives_smaller_deck(self):
        self.idea(50, '"><script>x')
        self.client.post("/deck", data={"seed": 1, "per_card": 3})
        self.assertIn("Not used with 3 symbols per card", self.page())
        self.assertNotIn("<script>x", self.page())
        self.client.post("/deck", data={"seed": 1, "per_card": 8})
        self.assertNotIn("<script>x", self.page("/cards"))

    def test_state_saved_before_ideas_existed_still_loads(self):
        (Path(self.data) / "state.json").write_text('{"seed": 5, "per_card": 4, "slots": [null]}')
        self.assertEqual(self.drawn(), generate_deck(range(13), 4, 5).cards)

    def test_freed_slot_is_reused(self):
        self.upload(picture("red"))
        self.upload(picture("blue"))
        url = re.search(r"/images/\w+", self.page())[0]
        with self.client.get(url) as response:
            self.assertEqual(response.mimetype, "image/webp")
        self.client.post(url + "/delete")
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.upload(picture("green")).json, {"slot": 0})

    def test_same_picture_twice_is_refused(self):
        # Two copies would give some cards two matches.
        self.upload(picture(), "first.png")
        response = self.upload(picture(compress_level=0), "copy.png")
        self.assertEqual(response.status_code, 400)
        self.assertIn("first.png", response.json["error"])

    def test_bad_upload(self):
        self.assertEqual(self.upload(b"<svg onload=alert(1)>").status_code, 400)
        self.assertEqual(self.client.post("/images").status_code, 400)

    def test_file_name_is_escaped(self):
        self.upload(picture(), "<script>x.png")
        self.assertNotIn("<script>x", self.page())


class PrintTests(WebCase):
    SETTINGS = {"paper": "A4", "diameter": 8.5, "tolerance": 2, "margin": 5}

    def setUp(self):
        super().setUp()
        self.login()

    def back(self, data):
        return self.client.post("/back", data={"image": (io.BytesIO(data), "back.png")})

    def files(self):
        return sorted(p.name for p in (Path(self.data) / "images").iterdir())

    def test_back_is_shown_replaced_and_removed(self):
        for color in ("red", "blue"):
            self.assertEqual(self.back(picture(color)).status_code, 200)
            url = re.search(r"/images/back-\w+", self.page("/cards"))[0]
            with self.client.get(url) as response:
                self.assertEqual(response.mimetype, "image/webp")
            self.assertEqual(len(self.files()), 1)
        self.client.post("/back/delete")
        self.assertNotIn("/images/back-", self.page("/cards"))
        self.assertEqual(self.files(), [])

    def test_same_picture_can_be_a_back_and_a_symbol(self):
        self.back(picture())
        self.assertEqual(self.upload(picture()).status_code, 200)
        self.client.post(re.search(r"/images/\w+", self.page())[0] + "/delete")
        self.assertEqual(self.client.get("/cards.pdf", query_string=self.SETTINGS).status_code, 200)

    def test_bad_back(self):
        self.assertEqual(self.back(b"nope").status_code, 400)
        self.assertEqual(self.client.post("/back").status_code, 400)

    def test_plan(self):
        self.upload(picture())
        plan = self.client.get("/print", query_string=self.SETTINGS).json
        self.assertEqual(plan, {"per_sheet": 6, "sheets": 10, "back": False, "missing": 56})

    def test_pdf_pages(self):
        for pages in (10, 20):  # without, then with a back
            response = self.client.get("/cards.pdf", query_string=self.SETTINGS)
            self.assertEqual(response.mimetype, "application/pdf")
            self.assertEqual(response.data.count(b"/Type /Page "), pages)
            self.assertNotIn(b"DeviceRGB", response.data)
            self.back(picture())

    def test_bad_settings(self):
        for bad in (
            {"paper": "A99"},
            {"diameter": "nan"},
            {"diameter": ""},
            {"diameter": 29},
            {"tolerance": -1},
            {"paper": "custom"},
        ):
            with self.subTest(bad):
                settings = {**self.SETTINGS, **bad}
                for path in ("/print", "/cards.pdf"):
                    self.assertEqual(self.client.get(path, query_string=settings).status_code, 400)


class LiveUpdateTests(WebCase):
    def setUp(self):
        super().setUp()
        self.login()

    def revision(self, path="/"):
        return re.search(r'data-revision="(.*?)"', self.page(path))[1]

    def test_page_shows_the_current_revision(self):
        before = self.revision()
        self.assertEqual(before, self.revision("/cards"))
        self.idea(1, "cat")
        self.assertNotEqual(before, self.revision())

    def test_every_change_is_announced_at_once(self):
        with self.client.get("/events") as response:
            self.assertEqual(response.mimetype, "text/event-stream")
            events = iter(response.response)
            self.assertEqual(next(events), f"data: {self.revision()}\n\n".encode())
            other = self.app.test_client()
            other.post("/login", data={"password": "secret"})
            for path, data in (
                ("/ideas/3", {"idea": "cat"}),
                ("/move", {"slot": 3, "category": "Family"}),
                ("/swap", {"a": 3, "b": 4}),
                ("/categories", {"name": "Pets"}),
                ("/categories/delete", {"name": "Pets"}),
                ("/deck", {"seed": 5, "per_card": 6}),
            ):
                with self.subTest(path), ThreadPoolExecutor() as pool:
                    waiting = pool.submit(next, events)
                    start = time.monotonic()
                    self.assertLess(other.post(path, data=data).status_code, 400)
                    self.assertTrue(waiting.result(5).startswith(b"data: "))
                    self.assertLess(time.monotonic() - start, 2)


class ImageTests(unittest.TestCase):
    def test_photo_reaches_its_corners(self):
        result = process_image(picture(size=(60, 80)))
        self.assertEqual((result.width, result.height), (60, 80))
        self.assertAlmostEqual(result.reach, 50)

    def test_transparent_border_is_trimmed_and_round_image_fills_its_circle(self):
        image = Image.new("RGBA", (400, 300))
        ImageDraw.Draw(image).ellipse((50, 50, 249, 249), fill="red")
        out = io.BytesIO()
        image.save(out, "PNG")
        result = process_image(out.getvalue())
        self.assertEqual((result.width, result.height), (200, 200))
        self.assertLess(result.reach, 103)

    def test_phone_photo_is_turned_upright_and_shrunk(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # rotated 90 degrees
        result = process_image(picture(size=(3000, 1500), fmt="JPEG", exif=exif))
        self.assertEqual((result.width, result.height), (512, 1024))

    def test_fully_transparent_is_refused(self):
        out = io.BytesIO()
        Image.new("RGBA", (10, 10)).save(out, "PNG")
        with self.assertRaises(ImageError):
            process_image(out.getvalue())


if __name__ == "__main__":
    unittest.main()
