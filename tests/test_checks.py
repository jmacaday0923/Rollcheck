import tempfile
import unittest
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from rollcheck.checks import Checker, steady
from rollcheck.config import Page, Setup, Site, Source

SITE = Site("Shop", "1", Source("", "", "", ""), {}, Setup([], "", ""), [Page("/", [])])


class CheckerTest(unittest.TestCase):
    """Real photos and comparisons, with the browser and server left out."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.check = Checker(SITE, Path(folder.name) / "site", "http://127.0.0.1:8080")
        self.colours = {}
        for name, value in {
            "serve": lambda *args: nullcontext(),
            "open_browser": lambda: nullcontext(),
            "browser_checks": self.take_photos,
            "smoke_checks": lambda *args: [],
        }.items():
            replaced = patch(f"rollcheck.checks.{name}", value)
            replaced.start()
            self.addCleanup(replaced.stop)
        quiet = redirect_stdout(StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def take_photos(self, site, browser, url, folder):
        for size in ("desktop", "phone"):
            Image.new("RGB", (10, 10), self.colours.get((folder.name, size), "white")).save(folder / f"home-{size}.png")
        return []

    def test_a_new_look_after_an_update_is_for_a_person_to_judge(self):
        self.colours["updated", "phone"] = "black"
        self.check("before")
        self.assertEqual(self.check("updated", baseline="before", must_match=False), {})
        self.assertEqual(list(self.check.needs_a_look), ["looks the same: home-phone.png"])
        self.assertTrue((self.check.screens / "changes/updated/home-phone.png").exists())

    def test_a_new_look_after_an_undo_is_a_failure(self):
        self.colours["undone", "desktop"] = "black"
        self.check("before")
        self.assertEqual(list(self.check("undone", baseline="before")), ["looks the same: home-desktop.png"])
        self.assertEqual(self.check.needs_a_look, {})

    def test_steady_counts_a_change_on_an_untouched_site(self):
        self.assertEqual(steady(self.check, 2), [])
        self.colours["again-2", "phone"] = "black"
        self.assertEqual(steady(self.check, 2), ["looks the same: home-phone.png"])
