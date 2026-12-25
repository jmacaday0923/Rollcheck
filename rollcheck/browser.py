"""Uses the site the way a customer does, in a real browser, and photographs each page."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from textwrap import shorten
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import Browser, Error, Page, expect, sync_playwright

from .config import Site, Step
from .config import Page as SitePage
from .report import CheckFailed

SIZES = {"desktop": (1280, 900), "phone": (390, 844)}
STEP_TIMEOUT = 15_000

# Lazy photos only load once they've been scrolled near.
LOAD_EVERYTHING = """async () => {
  for (let y = 0; y < document.body.scrollHeight; y += innerHeight / 2) {
    scrollTo(0, y);
    await new Promise((done) => setTimeout(done, 50));
  }
  scrollTo(0, 0);
  await document.fonts.ready;
  const shown = [...document.images].filter((image) => image.getClientRects().length);
  const decoded = Promise.all(shown.map((image) => image.decode().catch(() => {})));
  await Promise.race([decoded, new Promise((done) => setTimeout(done, 5000))]);
}"""


@contextmanager
def open_browser() -> Iterator[Browser]:
    # An installed Chrome by default. Set to "msedge", or "chromium" for Playwright's own.
    channel = os.environ.get("ROLLCHECK_BROWSER", "chrome")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        try:
            yield browser
        finally:
            browser.close()


@contextmanager
def visitor(browser: Browser, url: str, size: str = "desktop") -> Iterator[Page]:
    """A new visitor with an empty cart. Fails if anything on the site breaks while they look."""
    width, height = SIZES[size]
    context = browser.new_context(
        viewport={"width": width, "height": height},
        reduced_motion="reduce",
        locale="en-NZ",
        timezone_id="Pacific/Auckland",
    )
    problems = []
    host = urlsplit(url).netloc

    def on_response(response):
        if response.status >= 400 and urlsplit(response.url).netloc == host:
            problems.append(f"{urlsplit(response.url).path} answered {response.status}")

    try:
        page = context.new_page()
        page.set_default_timeout(STEP_TIMEOUT)
        page.on("pageerror", lambda error: problems.append(f"JavaScript error: {error.message}"))
        page.on("response", on_response)
        yield page
    except (Error, CheckFailed) as error:
        # The task that failed comes first, then anything that may explain it.
        problems.insert(0, str(error).strip().splitlines()[0])
    finally:
        context.close()
    if problems:
        raise CheckFailed("; ".join(dict.fromkeys(problems)))


def open_page(tab: Page, url: str, path: str) -> None:
    tab.goto(urljoin(url, path))
    if urlsplit(tab.url).netloc != urlsplit(url).netloc:
        raise CheckFailed(f"{path} led away from the site, to {tab.url}")


def do_task(browser: Browser, url: str, steps: list[Step]) -> None:
    with visitor(browser, url) as page:
        for step in steps:
            try:
                do_step(page, url, step)
            except (Error, AssertionError) as error:
                raise CheckFailed(f"couldn't {describe(step)}{explain(page, step)}") from error


def do_step(page: Page, url: str, step: Step) -> None:
    if step.open:
        open_page(page, url, step.open)
    elif step.click:
        # Only clicks what a person could: visible, enabled and not covered up.
        page.locator(step.click).click()
    else:
        # Inner text leaves out anything that's hidden.
        place = page.locator(step.inside)
        expect(place).to_contain_text(step.see, use_inner_text=True, ignore_case=True, timeout=STEP_TIMEOUT)


def describe(step: Step) -> str:
    if step.open:
        return f"open {step.open}"
    if step.click:
        return f"click {step.name or step.click}"
    return f"see {step.see!r} in {step.name or step.inside}"


def explain(page: Page, step: Step) -> str:
    """What was there instead, for whoever has to fix it."""
    if step.open:
        return ""
    found = page.locator(step.click or step.inside)
    try:
        if not found.count():
            return ", it isn't on the page"
        if step.see:
            text = " ".join(found.first.inner_text(timeout=1000).split())
            return f", it says {shorten(text, 60, placeholder=' …')!r}"
        if found.count() > 1:
            return f", there are {found.count()} of them"
        if not found.is_visible():
            return ", it's on the page but hidden"
        if not found.is_enabled(timeout=1000):
            return ", it's switched off"
        return ", something is in the way"
    except Error:
        return ""


def screenshot_name(page: SitePage, size: str) -> str:
    return f"{page.path.strip('/').replace('/', '-') or 'home'}-{size}.png"


def photograph(browser: Browser, url: str, page: SitePage, size: str, file: Path) -> None:
    with visitor(browser, url, size) as tab:
        open_page(tab, url, page.path)
        tab.wait_for_load_state("networkidle")
        tab.evaluate(LOAD_EVERYTHING)
        tab.wait_for_load_state("networkidle")
        file.write_bytes(settled_screenshot(tab))


def settled_screenshot(tab: Page, attempts: int = 20) -> bytes:
    """Waits until two photos in a row are identical, so nothing is caught half drawn."""
    last = b""
    for _ in range(attempts):
        shot = tab.screenshot(full_page=True, animations="disabled", caret="hide")
        if shot == last:
            return shot
        last = shot
        tab.wait_for_timeout(300)
    raise CheckFailed("the page never stopped changing")


def browser_checks(site: Site, browser: Browser, url: str, folder: Path) -> list[tuple]:
    checks = [
        (f"task: {task.name}", lambda task=task: do_task(browser, url, task.steps)) for task in site.tasks
    ]
    for page in site.pages:
        for size in SIZES:
            file = folder / screenshot_name(page, size)
            checks.append(
                (f"photo of {page.path} on a {size}", lambda page=page, size=size, file=file: photograph(browser, url, page, size, file))
            )
    return checks
