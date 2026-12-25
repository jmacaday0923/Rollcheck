import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from rollcheck.report import annotate


class AnnotateTest(unittest.TestCase):
    def output(self, value):
        printed = StringIO()
        with patch.dict(os.environ, {"GITHUB_ACTIONS": value}), redirect_stdout(printed):
            annotate("100% broken\nsecond line")
        return printed.getvalue()

    def test_keeps_a_long_message_on_one_line(self):
        self.assertEqual(self.output("true"), "::error::100%25 broken%0Asecond line\n")

    def test_says_nothing_outside_github(self):
        self.assertEqual(self.output(""), "")
