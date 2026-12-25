import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from rollcheck.build import BuildError, Database, build
from rollcheck.config import load_site
from rollcheck.shell import CommandError, retry

RATED = load_site(Path(__file__).parent.parent / "sites/rated.toml")
DATABASE = Database(user="root", password="not-a-real-secret")


class FakeRunner:
    """Answers like git and WP-CLI would, and records what was asked."""

    def __init__(self, site, setup_value=None, versions=None):
        self.site = site
        self.setup_value = setup_value or site.setup.value
        self.versions = {**site.plugins, **(versions or {})}
        self.theme = Path(site.source.theme).name
        self.custom = [Path(site.source.plugin).name]
        self.calls = []
        self.inputs = []

    def __call__(self, args, *, stdin=None):
        self.calls.append(args)
        self.inputs.append(stdin)
        if args[:2] == ["git", "-C"] and "checkout" in args:
            for folder in (self.site.source.theme, self.site.source.plugin):
                target = Path(args[2]) / folder
                target.mkdir(parents=True)
                (target / "code.php").write_text("<?php\n")
        if "stylesheet" in args:
            return self.theme + "\n"
        if "option" in args:
            return self.setup_value + "\n"
        if args[-2:] == ["core", "version"]:
            return self.site.wordpress + "\n"
        if "--field=name" in args:
            return "\n".join([*self.site.plugins, *self.custom])
        if "list" in args:
            return json.dumps([{"name": n, "status": "active", "version": v} for n, v in self.versions.items()])
        return ""

    def position(self, *words):
        for index, call in enumerate(self.calls):
            if all(word in call for word in words):
                return index
        raise AssertionError(f"never ran {words}")


class BuildTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "site"

    def build(self, runner):
        with redirect_stdout(StringIO()):
            build(RATED, self.path, "http://127.0.0.1:8080", DATABASE, runner)

    def test_installs_the_fixed_versions(self):
        runner = FakeRunner(RATED)
        self.build(runner)
        runner.position("core", "download", "--version=7.1.5")
        for slug, version in RATED.plugins.items():
            runner.position("plugin", "install", slug, f"--version={version}")

    def test_copies_the_theme_and_plugin(self):
        self.build(FakeRunner(RATED))
        self.assertTrue((self.path / "wp-content/themes/rated/code.php").is_file())
        self.assertTrue((self.path / "wp-content/plugins/rated-core/code.php").is_file())

    def test_activates_in_the_order_setup_needs(self):
        runner = FakeRunner(RATED)
        self.build(runner)
        order = [
            runner.position("plugin", "activate", "woocommerce"),
            runner.position("theme", "activate", "rated"),
            runner.position("plugin", "activate", "rated-core"),
            runner.position("rated", "setup"),
            runner.position("rewrite", "flush"),
        ]
        self.assertEqual(order, sorted(order))

    def test_password_is_never_an_argument(self):
        runner = FakeRunner(RATED)
        self.build(runner)
        self.assertFalse([call for call in runner.calls if any(DATABASE.password in word for word in call)])
        self.assertIn(DATABASE.password + "\n", runner.inputs)

    def test_marks_the_site_as_a_copy(self):
        runner = FakeRunner(RATED)
        self.build(runner)
        runner.position("config", "set", "ROLLCHECK_COPY", "true")

    def test_refuses_a_folder_with_files_in_it(self):
        self.path.mkdir()
        (self.path / "keep.txt").write_text("mine")
        runner = FakeRunner(RATED)
        with self.assertRaisesRegex(BuildError, "already has files"):
            self.build(runner)
        self.assertEqual(runner.calls, [])
        self.assertEqual((self.path / "keep.txt").read_text(), "mine")

    def test_notices_a_setup_that_stopped_part_way(self):
        with self.assertRaisesRegex(BuildError, "Setup didn't finish"):
            self.build(FakeRunner(RATED, setup_value="4"))

    def test_notices_a_custom_plugin_that_did_not_turn_on(self):
        runner = FakeRunner(RATED)
        runner.custom = []
        with self.assertRaisesRegex(BuildError, "Not active: rated-core"):
            self.build(runner)

    def test_notices_a_theme_that_did_not_turn_on(self):
        runner = FakeRunner(RATED)
        runner.theme = "twentytwentyfive"
        with self.assertRaisesRegex(BuildError, "The active theme is 'twentytwentyfive'"):
            self.build(runner)

    def test_every_command_avoids_admin_redirects(self):
        runner = FakeRunner(RATED)
        self.build(runner)
        for call in runner.calls:
            if call[0] == "wp":
                self.assertIn("--context=cli", call)

    def test_notices_a_plugin_at_the_wrong_version(self):
        with self.assertRaisesRegex(BuildError, "woocommerce should be active at 11.2.3"):
            self.build(FakeRunner(RATED, versions={"woocommerce": "11.4.1"}))


class RetryTest(unittest.TestCase):
    def test_tries_again_then_gives_up(self):
        for failures, attempts_made in ((2, 3), (3, 3)):
            calls = []

            def action():
                calls.append(1)
                if len(calls) <= failures:
                    raise CommandError("no network")
                return "done"

            with self.subTest(failures=failures), patch("rollcheck.shell.time.sleep"):
                if failures < 3:
                    self.assertEqual(retry(action), "done")
                else:
                    self.assertRaises(CommandError, retry, action)
                self.assertEqual(len(calls), attempts_made)
