import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from rollcheck.browser import do_task, open_browser, photograph
from rollcheck.compare import compare
from rollcheck.config import Page, Step
from rollcheck.report import CheckFailed

HEALTHY = """<!doctype html><html><head><link rel="icon" href="data:,"><style>
@keyframes spin { to { transform: rotate(360deg) } }
.spinner { width: 40px; height: 40px; background: teal; animation: spin 1s infinite }
#status b { text-transform: uppercase }
</style></head><body><h1>Shop</h1><div class="spinner"></div>
<button onclick="setTimeout(() => status.innerHTML = '<b>Added</b> for $<i>9</i>.50', 200)">Add to cart</button>
<p id="status"></p><p id="secret" hidden>Sold out</p>
<script>const status = document.querySelector('#status')</script>EXTRA</body></html>"""

ADD_TO_CART = [Step(open="/"), Step(click="button"), Step(see="added for $9.50", inside="#status")]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/")
            self.end_headers()
            return
        found = self.path == "/"
        self.send_response(200 if found else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if found:
            self.wfile.write(HEALTHY.replace("EXTRA", self.server.extra).encode())


class BrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Nothing here is slow, so a failure doesn't need the usual 15 seconds.
        cls.enterClassContext(patch("rollcheck.browser.STEP_TIMEOUT", 1500))
        cls.browser = cls.enterClassContext(open_browser())

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.extra = ""
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def photo(self, name, extra=""):
        self.server.extra = extra
        photograph(self.browser, self.url, Page("/", []), "phone", self.folder / name)
        return self.folder / name

    def assert_task_fails(self, extra, reason):
        self.server.extra = extra
        with self.assertRaisesRegex(CheckFailed, reason):
            do_task(self.browser, self.url, ADD_TO_CART)

    def test_a_working_button_passes(self):
        do_task(self.browser, self.url, ADD_TO_CART)

    def test_a_button_nobody_can_press_fails(self):
        for extra, reason in (
            ("<style>button { display: none }</style>", "it's on the page but hidden"),
            ("<style>button { visibility: hidden }</style>", "it's on the page but hidden"),
            ("<style>body::after { content: ''; position: fixed; inset: 0 }</style>", "something is in the way"),
            ("<script>document.querySelector('button').disabled = true</script>", "it's switched off"),
            ("<script>document.querySelector('button').remove()</script>", "it isn't on the page"),
            ("<button>Buy</button>", "there are 2 of them"),
        ):
            with self.subTest(extra):
                self.assert_task_fails(extra, f"couldn't click button, {reason}")

    def test_a_button_that_does_nothing_fails(self):
        self.assert_task_fails("<script>document.querySelector('button').onclick = null</script>", "couldn't see 'added for")

    def test_says_what_was_there_instead(self):
        self.assert_task_fails("<script>status.after(status.cloneNode()); status.id = 'x'</script>", "couldn't see 'added for .*, it says ''")

    def test_broken_code_and_missing_files_are_reported(self):
        self.assert_task_fails("<script>nothingHere()</script>", "JavaScript error: nothingHere is not defined")
        self.assert_task_fails("<script src='/gone.js'></script>", "/gone.js answered 404")

    def test_a_page_that_leaves_the_site_fails(self):
        with self.assertRaisesRegex(CheckFailed, "/away led away from the site"):
            photograph(self.browser, self.url, Page("/away", []), "phone", self.folder / "a.png")

    def test_hidden_text_does_not_count_as_seen(self):
        with self.assertRaisesRegex(CheckFailed, "couldn't see 'Sold out'"):
            do_task(self.browser, self.url, [Step(open="/"), Step(see="Sold out")])

    def test_photos_of_a_moving_page_are_identical(self):
        self.assertEqual(compare(self.photo("a.png"), self.photo("b.png")).share, 0)

    def test_a_photo_shows_a_missing_button(self):
        after = self.photo("b.png", "<style>button { visibility: hidden }</style>")
        self.assertTrue(compare(self.photo("a.png"), after).looks_different)

    def test_a_page_that_never_settles_is_reported(self):
        with self.assertRaisesRegex(CheckFailed, "never stopped changing"):
            self.photo("a.png", "<script>setInterval(() => status.textContent = Math.random(), 50)</script>")
