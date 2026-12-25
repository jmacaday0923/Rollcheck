import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from playwright.sync_api import Error

from film.edit import Timeline
from film.shoot import Film
from rollcheck.config import Step


class FilmTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "footage"
        with patch("sys.stdout", io.StringIO()):
            self.film = Film(self.folder)
        self.film.do_step = MagicMock()
        self.page = MagicMock()
        self.page.locator.return_value.first.bounding_box.return_value = {"x": 1, "y": 2, "width": 3, "height": 4}

    def test_keeps_what_was_printed_and_still_prints_it(self):
        print("Checking Rated: notes-updated", file=self.film)
        self.film.step(self.page, "http://site", Step(open="/cart/"))
        self.film.save()
        kept = json.loads((self.folder / "film.json").read_text(encoding="utf-8"))
        self.assertEqual([line["text"] for line in kept["lines"]], ["Checking Rated: notes-updated"])
        self.assertEqual(self.film.out.getvalue(), "Checking Rated: notes-updated\n")
        self.assertEqual([shot["label"] for shot in kept["shots"]], ["notes-updated"])

    def test_a_step_that_fails_still_fails(self):
        self.film.do_step.side_effect = Error("hidden")
        with self.assertRaises(Error):
            self.film.step(self.page, "http://site", Step(click="#buy"))
        self.assertEqual([shot["result"] for shot in self.film.shots], ["before", "failed"])

    def test_a_photo_that_cant_be_taken_changes_nothing(self):
        self.page.screenshot.side_effect = Error("closed")
        self.film.step(self.page, "http://site", Step(see="Hello"))
        self.film.do_step.assert_called_once()
        self.assertEqual(self.film.shots, [])

    def test_the_edit_finds_what_was_printed_and_leaves_out_notices(self):
        for line in ("Rated: notes", "  backed up", "::notice::kept", "  notes 1.0.0 -> 1.1.0", "Checking Rated: notes-updated"):
            print(line, file=self.film)
        self.film.save()
        self.assertEqual(
            Timeline(self.folder).section("Rated: notes", "Checking"), ["Rated: notes", "  backed up", "  notes 1.0.0 -> 1.1.0"]
        )


if __name__ == "__main__":
    unittest.main()
