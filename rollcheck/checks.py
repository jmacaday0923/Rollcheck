"""Every check on a site, in one go."""

from pathlib import Path

from .browser import SIZES, browser_checks, open_browser, screenshot_name
from .compare import compare
from .config import Site
from .report import CheckFailed, annotate, log_size, run_checks
from .server import serve
from .smoke import smoke_checks


class Checker:
    def __init__(self, site: Site, path: Path, url: str):
        self.site = site
        self.path = path
        self.url = url
        self.screens = path.parent / f"{path.name}-screens"
        self.report = path.parent / f"{path.name}-report.html"
        self.largest_change = 0.0
        self.needs_a_look: dict[str, str] = {}
        # Off when things are meant to fail, so the run page only shows real problems.
        self.annotates = True

    def __call__(
        self, label: str, baseline: str | None = None, since: int | None = None, must_match: bool = True
    ) -> dict[str, str]:
        """Checks the site, compares it with an earlier check if given one, and returns what failed and why.

        Only PHP errors logged after `since` count, or after now if it isn't given. An update may
        change the design without breaking anything, so with `must_match` off a page that looks
        different goes in `needs_a_look` for a person to judge.
        """
        print(f"Checking {self.site.name}: {label}", flush=True)
        since = log_size(self.path) if since is None else since
        folder = self.screens / label
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.png"):
            old.unlink()

        with serve(self.path, self.url, self.path.parent / f"{self.path.name}-server.log"), open_browser() as browser:
            checks = browser_checks(self.site, browser, self.url, folder)
            checks += smoke_checks(self.site, self.path, self.url, since)
            failures = run_checks(self.site.name, checks, "error" if self.annotates else "")

        self.largest_change = 0.0
        self.needs_a_look = {}
        if baseline:
            level = "warning" if not must_match else "error" if self.annotates else ""
            different = run_checks(self.site.name, self.comparisons(baseline, label), level)
            if must_match:
                failures |= different
            else:
                self.needs_a_look = different
            print(f"  largest visual change: {self.largest_change:.3%}", flush=True)
        return failures

    def comparisons(self, baseline: str, label: str) -> list[tuple]:
        names = [screenshot_name(page, size) for page in self.site.pages for size in SIZES]
        return [(f"looks the same: {name}", lambda name=name: self.compare(baseline, label, name)) for name in names]

    def compare(self, baseline: str, label: str, name: str) -> None:
        before, after = self.screens / baseline / name, self.screens / label / name
        missing = [file for file in (before, after) if not file.exists()]
        if missing:
            raise CheckFailed(f"there is no photo at {missing[0].parent.name}/{name}")
        result = compare(before, after, self.screens / "changes" / label / name)
        self.largest_change = max(self.largest_change, result.share)
        if result.looks_different:
            raise CheckFailed(str(result))


def steady(check: Checker, times: int) -> list[str]:
    """Checks an untouched site again and again. Any failure is a false alarm."""
    failures = list(check("before"))
    largest = 0.0
    for turn in range(1, times + 1):
        failures += check(f"again-{turn}", baseline="before")
        largest = max(largest, check.largest_change)
    annotate(
        f"{check.site.name}: checked {times} more times without touching it. "
        f"{len(failures)} false alarms, largest visual change {largest:.3%}.",
        level="notice",
    )
    return failures
