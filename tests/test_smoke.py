import json
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from urllib.parse import parse_qs

from rollcheck.config import Cart, Page, Setup, Site, Source
from rollcheck.smoke import smoke

PRODUCT = "/product/clear-safety-glasses/"
SITE = Site(
    name="Shop",
    wordpress="7.1.5",
    source=Source("", "", "", ""),
    plugins={},
    setup=Setup([], "", ""),
    pages=[Page("/", ["Welcome & hello"])],
    cart=Cart(PRODUCT, "Clear safety glasses"),
)


class Shop(BaseHTTPRequestHandler):
    """A tiny store that can be told to break."""

    def log_message(self, *args):
        pass

    def answer(self, status, body, cookie=None):
        self.send_response(status)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body.encode())

    def page(self, body, cookie=None):
        count = 1 if cookie or "cart=1" in self.headers.get("Cookie", "") else 0
        self.answer(200, f"<header><span data-cart-count>{count}</span></header>{body}", cookie)

    def do_GET(self):
        broken = self.server.broken
        if self.path == "/":
            self.answer(500, "") if broken == "home" else self.page("Welcome &amp; hello")
        elif self.path == PRODUCT:
            button = "" if broken == "button" else '<button type="submit">Add to cart</button>'
            self.page(
                '<form><input name="search" value="x"></form>'
                '<form data-add-to-cart><input name="quantity" value="1">'
                f'<input type="hidden" name="add-to-cart" value="7">{button}</form>'
            )
        elif self.path == "/shop/":
            self.page("")
        else:
            name = "Face shield" if broken == "wrong item" else "Clear safety glasses"
            self.answer(200, json.dumps({"items": [{"name": name}]}))

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        added = form == {"quantity": ["1"], "add-to-cart": ["7"]} and self.server.broken != "cart"
        self.page("", "cart=1; Path=/" if added else None)


class SmokeTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
        self.server.broken = None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)

    def failures(self, broken=None):
        self.server.broken = broken
        with redirect_stdout(StringIO()):
            return smoke(SITE, self.path, f"http://127.0.0.1:{self.server.server_port}")

    def write_log(self, line):
        (self.path / "wp-content").mkdir()
        (self.path / "wp-content/debug.log").write_text(line)

    def test_a_healthy_site_passes(self):
        self.assertEqual(self.failures(), [])

    def test_catches_a_broken_page(self):
        self.assertEqual(self.failures("home"), ["page /"])

    def test_catches_every_kind_of_broken_cart(self):
        for broken in ("button", "cart", "wrong item"):
            with self.subTest(broken):
                self.assertEqual(self.failures(broken), ["add to cart"])

    def test_catches_a_fatal_error_in_the_log(self):
        self.write_log("[25-Dec-2026 00:00:00 UTC] PHP Fatal error:  Uncaught Error: gone\n")
        self.assertEqual(self.failures(), ["no fatal PHP errors"])

    def test_ignores_warnings_in_the_log(self):
        self.write_log("[25-Dec-2026 00:00:00 UTC] PHP Deprecated:  Old function\n")
        self.assertEqual(self.failures(), [])
