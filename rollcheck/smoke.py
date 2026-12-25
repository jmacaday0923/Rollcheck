"""Quick checks that a freshly built site works, before anything is updated."""

import json
import re
import urllib.error
import urllib.request
from html import unescape
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlencode, urljoin

from .config import Cart, Site
from .report import annotate

FATAL = re.compile(r"PHP (?:Fatal|Parse|Recoverable fatal) error.*")
CART_COUNT = re.compile(r"data-cart-count[^>]*>\s*(\d+)\s*<")


class CheckFailed(Exception):
    pass


class Browser:
    """One visitor: keeps cookies between requests, runs no JavaScript."""

    def __init__(self, base: str):
        self.base = base
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def open(self, path: str, form: dict[str, str] | None = None) -> tuple[int, str]:
        data = urlencode(form).encode() if form is not None else None
        try:
            with self.opener.open(urljoin(self.base, path), data, timeout=60) as response:
                return response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read().decode("utf-8", "replace")


class BuyForm(HTMLParser):
    """The product form's fields, and whether it has a button that can be pressed."""

    def __init__(self, html: str):
        super().__init__()
        self.inside = False
        self.fields: dict[str, str] = {}
        self.button = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "form" and "data-add-to-cart" in values:
            self.inside = True
        elif self.inside and tag == "input" and values.get("name"):
            self.fields[values["name"]] = values.get("value") or ""
        elif self.inside and tag == "button" and values.get("type") == "submit" and "disabled" not in values:
            self.button = True

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


def check_page(browser: Browser, path: str, contains: list[str]) -> None:
    status, html = browser.open(path)
    if status != 200:
        raise CheckFailed(f"{path} answered {status}")
    text = unescape(html)
    missing = [wanted for wanted in contains if wanted not in text]
    if missing:
        raise CheckFailed(f"{path} is missing {missing}")


def cart_count(html: str) -> int:
    match = CART_COUNT.search(html)
    if not match:
        raise CheckFailed("the header has no cart count")
    return int(match.group(1))


def check_add_to_cart(browser: Browser, cart: Cart) -> None:
    _, html = browser.open(cart.product)
    if cart_count(html) != 0:
        raise CheckFailed("a new visitor's cart isn't empty")
    form = BuyForm(html)
    if not form.button or not form.fields.get("add-to-cart"):
        raise CheckFailed(f"{cart.product} has no working Add to cart form")

    status, _ = browser.open(cart.product, form.fields)
    if status != 200:
        raise CheckFailed(f"adding to the cart answered {status}")

    _, html = browser.open("/shop/")
    if cart_count(html) != 1:
        raise CheckFailed(f"the cart shows {cart_count(html)} items after adding 1")

    status, body = browser.open("/wp-json/wc/store/v1/cart")
    if status != 200:
        raise CheckFailed(f"the cart data answered {status}")
    names = [unescape(item["name"]) for item in json.loads(body)["items"]]
    if names != [cart.name]:
        raise CheckFailed(f"the cart holds {names}, not {cart.name}")


def check_log(path: Path) -> None:
    log = path / "wp-content/debug.log"
    if not log.exists():
        return
    errors = FATAL.findall(log.read_text(encoding="utf-8", errors="replace"))
    if errors:
        raise CheckFailed(f"{len(errors)} PHP errors, first: {errors[0]}")


def smoke(site: Site, path: Path, url: str) -> list[str]:
    """Runs every check and returns what failed."""
    checks = [(f"page {page.path}", lambda page=page: check_page(Browser(url), page.path, page.contains)) for page in site.pages]
    if site.cart:
        checks.append(("add to cart", lambda: check_add_to_cart(Browser(url), site.cart)))
    checks.append(("no fatal PHP errors", lambda: check_log(path)))

    failures = []
    for name, check in checks:
        try:
            check()
            print(f"  pass  {name}", flush=True)
        except (CheckFailed, OSError, ValueError, KeyError) as error:
            print(f"  FAIL  {name}: {error}", flush=True)
            annotate(f"{site.name}, {name}: {error}")
            failures.append(name)
    return failures
