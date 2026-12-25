import json
import re
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path

from rollcheck.config import Planted, Setup, Site, Source, Update
from rollcheck.fingerprint import take_fingerprint
from rollcheck.planted import plant
from rollcheck.shell import WP, CommandError
from rollcheck.update import UpdateError, update_all
from tests.test_undo import FakeSite

GOOD = Update("shop", "2.0", ["shop", "update-db"])
BUTTON = Planted("quick-enquiry", ["task: buy"], ["page /"], "hidden")
PRICES = Planted("price-tidy", ["task: buy"], ["page /"], "wrong price", changes_database=True)


class PlantedSite(FakeSite):
    """Installs the real planted plugins from the zips Rollcheck makes."""

    def __call__(self, args, *, stdin=None):
        words = [word for word in args[1:] if not word.startswith("--")]
        match words:
            case ["plugin", "install", package]:
                with zipfile.ZipFile(package) as archive:
                    archive.extractall(self.path / "wp-content/plugins")
                if self.plugin_version("price-tidy") == "1.1.0":
                    self.tables["wp_postmeta"] = "rounded"
                return ""
            case ["plugin", "get", plugin] if plugin != "shop" and "--field=title" not in args:
                return json.dumps({"version": self.plugin_version(plugin), "status": "active"})
        return super().__call__(args, stdin=stdin)

    def plugin_version(self, plugin):
        file = self.path / f"wp-content/plugins/{plugin}/{plugin}.php"
        return re.search(r"Version: (\S+)", file.read_text(encoding="utf-8"))[1] if file.exists() else ""


class Checks:
    largest_change = 0.0
    annotates = True

    def __init__(self, site):
        self.site = site
        self.needs_a_look = {}
        self.baselines = []
        self.screens = site.path.parent / "screens"
        self.report = site.path.parent / "report.html"
        self.blind = False

    def __call__(self, label, baseline=None, since=None, must_match=True):
        self.baselines.append((label, baseline))
        if self.blind:
            return {}
        if self.site.plugin_version("quick-enquiry") == "1.1.0":
            return {"task: buy": "the button is hidden"}
        if self.site.tables.get("wp_postmeta") == "rounded":
            return {"task: buy": "wrong price"}
        return {}


class PlantedTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site = PlantedSite(Path(folder.name) / "site")
        self.site.tables["wp_postmeta"] = "prices"
        self.wp = WP(self.site.path, self.site)
        self.check = Checks(self.site)
        output = redirect_stdout(StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def plant(self, *planted, updates=(GOOD,)):
        site = Site("Shop", "1", Source("", "", "", ""), {}, Setup([], "", ""), [], updates=list(updates), planted=list(planted))
        return plant(site, self.wp, self.check)

    def test_keeps_the_good_update_and_undoes_the_bad_ones(self):
        self.assertEqual(self.plant(BUTTON, PRICES), [])
        self.assertEqual(self.site.version, "2.0")
        self.assertEqual(self.site.tables["wp_shop_new"], "made by 2.0")
        self.assertEqual(self.site.tables["wp_postmeta"], "prices")
        for plugin in ("quick-enquiry", "price-tidy"):
            self.assertEqual(self.site.plugin_version(plugin), "1.0.0")
        report = self.check.report.read_text(encoding="utf-8")
        self.assertIn("1 of 3 updates worked. 2 broke something, so they were undone.", report)
        self.assertIn("made to break it on purpose: Quick-Enquiry &amp; Co, Price-Tidy &amp; Co.", report)

    def test_compares_with_how_the_site_looked_after_the_last_kept_update(self):
        self.plant(BUTTON)
        self.assertEqual(
            self.check.baselines,
            [
                ("before", None),
                ("shop-updated", "before"),
                ("quick-enquiry-updated", "shop-updated"),
                ("quick-enquiry-undone", "shop-updated"),
            ],
        )

    def test_fails_if_a_bad_update_is_kept(self):
        self.check.blind = True
        self.assertEqual(self.plant(BUTTON), ["quick-enquiry breaks the site but was kept"])

    def test_fails_if_the_wrong_check_noticed(self):
        problems = self.plant(replace(BUTTON, breaks=["page /cart/"], still_passes=["task: buy"]))
        self.assertEqual(len(problems), 2)
        self.assertIn("page /cart/ didn't notice quick-enquiry", problems)

    def test_fails_if_the_cause_is_wrong(self):
        self.assertIn("blamed for the wrong thing", self.plant(replace(BUTTON, cause="crashes"))[0])

    def test_fails_if_the_files_alone_were_enough(self):
        self.assertIn("fixed by the files alone", self.plant(replace(BUTTON, changes_database=True))[0])

    def test_fails_if_a_good_update_is_undone(self):
        bad = BUTTON.broken
        self.assertIn("is a good update but was undone", self.plant(BUTTON, updates=[bad])[0])

    def test_never_plants_in_a_site_it_did_not_build(self):
        self.site.is_copy = False
        with self.assertRaisesRegex(RuntimeError, "wasn't built by Rollcheck"):
            self.plant(BUTTON)
        self.assertEqual(self.site.plugin_version("quick-enquiry"), "")

    def test_an_update_that_stops_part_way_is_undone(self):
        before = take_fingerprint(self.wp)

        def half_done(args, **options):
            if "update-db" in args:
                self.site.tables["wp_half"] = "started"
                raise CommandError("the database update stopped")
            return self.site(args, **options)

        site = Site("Shop", "1", Source("", "", "", ""), {}, Setup([], "", ""), [])
        [outcome] = update_all(site, WP(self.site.path, half_done), self.check, [GOOD])
        self.assertFalse(outcome.kept)
        self.assertIn("the database update stopped", outcome.cause)
        self.assertEqual(take_fingerprint(self.wp), before)

    def test_does_not_blame_an_update_when_the_undo_does_not_help(self):
        site = Site("Shop", "1", Source("", "", "", ""), {}, Setup([], "", ""), [])
        with self.assertRaisesRegex(UpdateError, "the update may not be the cause: page /"):
            update_all(site, self.wp, lambda *args, **options: {"page /": "answered 500"}, [GOOD])


class PluginFilesTest(unittest.TestCase):
    def test_every_planted_plugin_only_works_in_a_copy(self):
        files = sorted((Path(__file__).parent.parent / "planted").glob("*/*/*.php"))
        self.assertEqual(len(files), 6)
        for file in files:
            with self.subTest(file.parent):
                text = file.read_text(encoding="utf-8")
                self.assertIn(f" * Version: {file.parent.name}\n", text)
                self.assertLess(text.index("! defined( 'ROLLCHECK_COPY' )"), text.index("add_action"))
