import tempfile
import unittest
from pathlib import Path

from PIL import Image

from rollcheck.compare import compare


class CompareTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def photo(self, name, size=(200, 100), colour="white", block=None, block_colour="black"):
        image = Image.new("RGB", size, colour)
        if block:
            image.paste(block_colour, block)
        image.save(self.folder / name)
        return self.folder / name

    def test_the_same_photo_has_not_changed(self):
        result = compare(self.photo("a.png"), self.photo("b.png"))
        self.assertEqual((result.share, result.looks_different), (0, False))

    def test_a_faint_colour_drift_is_ignored(self):
        result = compare(self.photo("a.png"), self.photo("b.png", colour=(240, 240, 240)))
        self.assertFalse(result.looks_different)

    def test_a_missing_button_is_found_and_marked(self):
        before = self.photo("a.png", block=(10, 20, 50, 40))
        marked = self.folder / "changes/b.png"
        result = compare(before, self.photo("b.png"), marked)
        self.assertEqual(result.box, (10, 20, 50, 40))
        self.assertAlmostEqual(result.share, 0.04)
        with Image.open(marked) as image:
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
            self.assertGreater(image.getpixel((20, 30))[0], image.getpixel((20, 30))[1])

    def test_a_change_in_one_colour_only_is_found(self):
        after = self.photo("b.png", block=(0, 0, 50, 50), block_colour=(255, 255, 0))
        self.assertTrue(compare(self.photo("a.png"), after).looks_different)

    def test_a_longer_page_is_found_even_when_the_extra_part_is_white(self):
        result = compare(self.photo("a.png"), self.photo("b.png", size=(200, 120)))
        self.assertTrue(result.looks_different)
        self.assertIn("height went from 100 to 120", str(result))
