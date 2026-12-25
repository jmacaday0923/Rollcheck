import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from rollcheck.backup import BackupError, create_backup, latest_backup, restore
from rollcheck.config import Page, Setup, Site, Source, Update
from rollcheck.fingerprint import differences, first_difference, plain_structure, take_fingerprint
from rollcheck.shell import WP, CommandError
from rollcheck.update import UpdateError, back_up_and_update, check_before, drill

UPDATE = Update("shop", "2.0", ["shop", "update-db"])


class FakeSite:
    """A small site with real files and a pretend database."""

    def __init__(self, path):
        self.path = path
        self.is_copy = True
        self.update_works = True
        self.import_works = True
        self.calls = []
        self.tables = {"wp_options": "a row", "wp_commentmeta": "empty"}
        self.write("wp-content/plugins/shop/shop.php", "<?php\n/* Plugin Name: Shop */\n// 1.0")
        self.write("wp-content/plugins/shop/readme.txt", "Shop")
        self.write("wp-content/plugins/shop/old/only-in-1.php", "<?php")
        self.write("wp-content/uploads/photo.jpg", "photo")
        self.write("wp-content/debug.log", "before")

    def write(self, name, text):
        file = self.path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    @property
    def version(self):
        text = (self.path / "wp-content/plugins/shop/shop.php").read_text(encoding="utf-8")
        return "2.0" if "// 2.0" in text else "1.0"

    def __call__(self, args, *, stdin=None):
        words = [word for word in args[1:] if not word.startswith("--")]
        self.calls.append(words)
        match words:
            case ["config", "has", "ROLLCHECK_COPY"]:
                if not self.is_copy:
                    raise CommandError("no such constant")
            case ["db", "export", file]:
                Path(file).write_text(json.dumps(self.tables), encoding="utf-8")
            case ["db", "reset"]:
                self.tables = {}
            case ["db", "import", file]:
                self.tables.update(json.loads(Path(file).read_text(encoding="utf-8")))
                if not self.import_works:
                    self.tables["wp_options"] = "a r?w"
            case ["db", "query"]:
                return self.query(stdin)
            case ["plugin", "get", plugin] if "--field=title" in args:
                return f"{plugin.title()} &amp; Co"
            case ["plugin", "get", "shop"]:
                return json.dumps({"version": self.version, "status": "active"})
            case ["plugin", "update", "shop"] if self.update_works:
                self.write("wp-content/plugins/shop/shop.php", "<?php\n/* Plugin Name: Shop */\n// 2.0")
                self.write("wp-content/plugins/shop/new/deep/only-in-2.php", "<?php")
                (self.path / "wp-content/plugins/shop/old/only-in-1.php").unlink()
                (self.path / "wp-content/plugins/shop/old").rmdir()
            case ["shop", "update-db"]:
                self.tables["wp_shop_new"] = "made by 2.0"
        return ""

    def query(self, sql):
        if sql.startswith("SHOW TABLES"):
            return "\n".join(self.tables)
        if sql.startswith("CHECKSUM"):
            return "\n".join(f"site.{name}\t{hash(rows)}" for name, rows in self.tables.items())
        if sql.startswith("SHOW CREATE"):
            return "\n".join(f"{name}\tCREATE TABLE" for name in self.tables)
        self.tables["rollcheck_leftover"] = "1"
        self.tables["wp_options"] = "fewer rows"
        del self.tables["wp_commentmeta"]
        return ""


class FakeChecker:
    largest_change = 0.0
    needs_a_look = {}

    def __init__(self, result):
        self.result = result
        self.labels = []

    def __call__(self, label, baseline=None, since=None, must_match=True):
        self.labels.append((label, baseline, must_match))
        return self.result()


class UndoTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site = FakeSite(Path(folder.name) / "site")
        self.wp = WP(self.site.path, self.site)
        self.before = take_fingerprint(self.wp)
        output = redirect_stdout(StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def test_undo_puts_everything_back(self):
        backup = back_up_and_update(self.wp, UPDATE)
        self.assertNotEqual(take_fingerprint(self.wp), self.before)
        restore(self.wp, backup)
        self.assertEqual(take_fingerprint(self.wp), self.before)
        self.assertFalse((self.site.path / "wp-content/plugins/shop/new").exists())

    def test_undo_handles_a_file_and_folder_that_swapped_places(self):
        backup = create_backup(self.wp, "shop", "1.0")
        photo = self.site.path / "wp-content/uploads/photo.jpg"
        photo.unlink()
        self.site.write("wp-content/uploads/photo.jpg/inside.txt", "now a folder")
        old = self.site.path / "wp-content/plugins/shop/old"
        (old / "only-in-1.php").unlink()
        old.rmdir()
        old.write_text("now a file")
        restore(self.wp, backup)
        self.assertEqual(take_fingerprint(self.wp), self.before)

    def test_undo_keeps_the_error_log(self):
        backup = create_backup(self.wp, "shop", "1.0")
        self.site.write("wp-content/debug.log", "what went wrong")
        restore(self.wp, backup)
        self.assertEqual((self.site.path / "wp-content/debug.log").read_text(), "what went wrong")

    def test_a_backup_works_after_being_loaded_again(self):
        made = create_backup(self.wp, "shop", "1.0")
        self.assertEqual(latest_backup(self.site.path), made)

    def test_the_latest_finished_backup_is_used(self):
        create_backup(self.wp, "first", "1.0")
        second = create_backup(self.wp, "second", "1.0")
        unfinished = create_backup(self.wp, "third", "1.0")
        (unfinished.folder / "backup.json").unlink()
        self.assertEqual(latest_backup(self.site.path), second)

    def test_a_damaged_backup_changes_nothing(self):
        for name in ("database.sql", "files/wp-content/uploads/photo.jpg"):
            with self.subTest(name):
                backup = back_up_and_update(self.wp, UPDATE) if self.site.version == "1.0" else backup
                (backup.folder / name).write_text("damaged")
                updated = take_fingerprint(self.wp)
                with self.assertRaisesRegex(BackupError, "has changed since it was made"):
                    restore(self.wp, backup)
                self.assertEqual(take_fingerprint(self.wp), updated)

    def test_reports_a_restore_that_does_not_match(self):
        backup = create_backup(self.wp, "shop", "1.0")
        self.site.import_works = False
        with self.assertRaisesRegex(BackupError, "doesn't match its backup: table wp_options"):
            restore(self.wp, backup)

    def test_never_touches_a_site_it_did_not_build(self):
        backup = create_backup(self.wp, "shop", "1.0")
        self.site.is_copy = False
        self.site.calls.clear()
        for action in (lambda: back_up_and_update(self.wp, UPDATE), lambda: restore(self.wp, backup)):
            with self.assertRaisesRegex(BackupError, "wasn't built by Rollcheck"):
                action()
        changing = [call for call in self.site.calls if call[:2] in (["db", "reset"], ["db", "import"], ["plugin", "update"])]
        self.assertEqual(changing, [])

    def test_does_not_trust_an_update_that_only_says_it_worked(self):
        self.site.update_works = False
        with self.assertRaisesRegex(UpdateError, "shop is at 1.0 after updating, not 2.0"):
            back_up_and_update(self.wp, UPDATE)

    def test_drill_checks_after_the_update_and_after_the_undo(self):
        site = Site("Shop", "1", Source("", "", "", ""), {}, Setup([], "", ""), [Page("/", [])], updates=[UPDATE])
        checks = FakeChecker(lambda: {"page /": "gone"} if self.site.version == "2.0" else {})
        self.assertEqual(drill(site, self.wp, checks), ["page / after updating shop"])
        self.assertEqual(checks.labels, [("before", None, True), ("shop-updated", "before", False), ("shop-undone", "before", True)])
        self.assertEqual(take_fingerprint(self.wp), self.before)

    def test_a_site_with_problems_is_not_updated(self):
        with self.assertRaisesRegex(UpdateError, "already has problems.*add to cart"):
            check_before(FakeChecker(lambda: {"add to cart": "no button"}))


class DifferencesTest(unittest.TestCase):
    def test_a_restored_table_may_name_its_character_set(self):
        before = "`name` varchar(9) COLLATE utf8mb4_unicode_520_ci NOT NULL"
        after = "`name` varchar(9) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_520_ci NOT NULL"
        self.assertEqual(plain_structure(after), before)

    def test_a_real_difference_still_counts(self):
        before = "`name` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_520_ci"
        for old, new in (("unicode_520", "general"), ("utf8mb4", "latin1"), ("text", "longtext")):
            with self.subTest(new):
                self.assertNotEqual(plain_structure(before), plain_structure(before.replace(old, new)))

    def test_says_what_is_different(self):
        self.assertEqual(first_difference(r"rows 1\nCREATE", r"rows 2\nCREATE"), "'rows 1' became 'rows 2'")

    def test_finds_added_changed_and_removed(self):
        self.assertEqual(differences({"a": "1", "b": "1", "c": "1"}, {"b": "2", "c": "1", "d": "1"}), ["a", "b", "d"])
