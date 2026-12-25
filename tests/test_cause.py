import tempfile
import unittest
from pathlib import Path

from rollcheck.cause import find_cause

CRASH = (
    "[25-Dec-2026 01:20:06 UTC] PHP Fatal error:  Uncaught Error: Call to undefined function cart_notes() "
    "in /srv/my site/wp-content/plugins/{owner}/inc/cart.php:20\nStack trace:\n#0 {{main}}\n  thrown in /x.php on line 20\n"
)


class CauseTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.log = self.path / "wp-content/debug.log"
        self.log.parent.mkdir()

    def cause(self, failures, since=0):
        return find_cause(self.path, "cart-notes", "1.1.0", failures, since)

    def test_names_the_line_that_crashed(self):
        self.log.write_text(CRASH.format(owner="cart-notes"))
        self.assertEqual(
            self.cause({"page /cart/": "answered 500"}),
            "cart-notes 1.1.0 crashes: Error: Call to undefined function cart_notes() (inc/cart.php line 20)",
        )

    def test_says_when_the_update_crashed_another_plugin(self):
        self.log.write_text(CRASH.format(owner="other"))
        self.assertTrue(self.cause({"page /": "answered 500"}).startswith("other crashes with cart-notes 1.1.0: Error"))

    def test_reads_an_error_that_was_not_thrown(self):
        self.log.write_text("PHP Fatal error:  Allowed memory size exhausted in /srv/wp-includes/load.php on line 9\n")
        self.assertIn("Allowed memory size exhausted (load.php line 9)", self.cause({"page /": "answered 500"}))

    def test_ignores_crashes_from_before_the_update(self):
        self.log.write_text(CRASH.format(owner="other"))
        failures = {"page /": "missing", "task: add to cart": "couldn't click it", "task: later": "no"}
        self.assertEqual(
            self.cause(failures, self.log.stat().st_size),
            "with cart-notes 1.1.0, a customer can't finish \"add to cart\": couldn't click it",
        )

    def test_falls_back_to_the_first_check_that_failed(self):
        self.assertEqual(
            self.cause({"page /": "missing 'Shop'"}), "with cart-notes 1.1.0, this check fails: page /: missing 'Shop'"
        )
