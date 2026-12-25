import re
import unittest
from pathlib import Path

from rollcheck.config import load_site

SITES = sorted((Path(__file__).parent.parent / "sites").glob("*.toml"))


class ConfigTest(unittest.TestCase):
    def test_every_site_loads_with_fixed_versions(self):
        self.assertEqual([path.stem for path in SITES], ["rated", "underglow"])
        for path in SITES:
            with self.subTest(path.stem):
                site = load_site(path)
                self.assertRegex(site.source.commit, r"^[0-9a-f]{40}$")
                for version in [site.wordpress, *site.plugins.values()]:
                    self.assertTrue(re.fullmatch(r"\d+(\.\d+)+", version), version)
                self.assertTrue(site.pages)
