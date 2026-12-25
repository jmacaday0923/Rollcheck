import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from rollcheck.client_report import MARGIN, NARROWEST, around, closeups, plain_names, summary, write_report
from rollcheck.config import Page, Setup, Site, Source, Task
from rollcheck.update import Outcome

SITE = Site(
    "Shop", "1", Source("", "", "", ""), {}, Setup([], "", ""),
    [Page("/", [], "Home page"), Page("/cart/", [], "Cart page")],
    tasks=[Task("add to cart", [])],
)  # fmt: skip
GOOD = Outcome("good", "1.0", "2.0", True, title="Good <Plugin>", baseline="before")
CHANGED = Outcome(
    "changed", "1.0", "2.0", True, title="Changed", baseline="before",
    needs_a_look={"looks the same: cart-desktop.png": "20% changed"},
)  # fmt: skip
BAD = Outcome(
    "bad", "1.0", "2.0", False, {"task: add to cart": "x", "page /cart/": "answered 500", "photo of /cart/ on a phone": "x"},
    "bad 2.0 crashes: Call to <b>", title="Bad", baseline="before",
)  # fmt: skip


class ClientReportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def photo(self, label, block=None, size=(1280, 3000)):
        file = self.folder / label / "cart-desktop.png"
        file.parent.mkdir(exist_ok=True)
        image = Image.new("RGB", size, "white")
        if block:
            image.paste("black", block)
        image.save(file)
        return file

    def report(self, *outcomes):
        file = self.folder / "report.html"
        write_report(SITE, list(outcomes), self.folder, file, today=date(2026, 12, 5))
        return file.read_text(encoding="utf-8")

    def test_says_what_was_kept_and_what_was_undone(self):
        html = self.report(GOOD, BAD)
        self.assertIn("5 December 2026", html)
        self.assertIn("1 of 2 updates worked. 1 broke something, so it was undone. Shop passes every check.", html)
        self.assertIn("Still at 1.0. 2.0 was undone.", html)
        self.assertIn("on a test copy, not on the live site", html)

    def test_text_from_a_plugin_cannot_become_code(self):
        html = self.report(GOOD, BAD)
        self.assertIn("Good &lt;Plugin&gt;", html)
        self.assertIn("<p>This version crashes: Call to &lt;b&gt;.</p>", html)

    def test_names_each_failed_thing_once_in_plain_words(self):
        self.assertEqual(plain_names(SITE, BAD.failures), ["Add to cart", "Cart page"])

    def test_sections_only_appear_when_they_have_something_in_them(self):
        html = self.report(GOOD)
        self.assertNotIn("Undone", html)
        self.assertNotIn("Please take a look", html)
        self.assertNotIn("<h2 class=\"good\">", self.report(BAD))

    def test_shows_a_changed_page_before_and_after_in_one_file(self):
        self.photo("before", (0, 1000, 300, 1100))
        self.photo("changed-updated")
        html = self.report(CHANGED)
        self.assertIn("Please take a look", html)
        self.assertIn('alt="Cart page on a computer, before the update"', html)
        self.assertEqual(len(re.findall(r'<img src="data:image/webp;base64,', html)), 2)
        self.assertNotRegex(html, r'(src|href)="(?!data:)')

    def test_a_missing_photo_does_not_stop_the_report(self):
        self.assertNotIn("<img", self.report(CHANGED))

    def test_photos_are_cropped_to_what_changed(self):
        before = self.photo("before", (0, 1000, 300, 1100))
        after = self.photo("after")
        seen = []
        with patch("rollcheck.client_report.embedded", lambda image: seen.append(image) or ""):
            closeups(before, after)
        self.assertEqual([image.size for image in seen], [(NARROWEST, 100 + 2 * MARGIN)] * 2)

    def test_the_part_shown_stays_on_the_page(self):
        for box, size, wanted in (
            ((1200, 0, 1280, 50), (1280, 900), (640, 0, 1280, 190)),
            ((0, 500, 1280, 3000), (1280, 3000), (0, 360, 1280, 2536)),
            ((100, 100, 200, 200), (390, 300), (0, 0, 390, 300)),
        ):
            with self.subTest(box):
                self.assertEqual(around(box, size), wanted)

    def test_a_short_page_has_no_blank_strip_under_it(self):
        seen = []
        with patch("rollcheck.client_report.embedded", lambda image: seen.append(image.height) or ""):
            closeups(self.photo("before", (0, 0, 1280, 3000)), self.photo("after", size=(1280, 900)))
        self.assertEqual(seen, [2176, 900])

    def test_counts_read_properly(self):
        for kept, undone, wanted in (
            (1, 0, "The update worked."),
            (3, 0, "All 3 updates worked."),
            (0, 1, "The update broke something, so it was undone."),
            (3, 3, "3 of 6 updates worked. 3 broke something, so they were undone."),
        ):
            with self.subTest(wanted):
                self.assertEqual(summary(SITE, [GOOD] * kept, [BAD] * undone), f"{wanted} Shop passes every check.")
