"""Runs a Rollcheck command as usual, and keeps what it printed and a photo of every step it took in the browser.

python -m film.shoot build/footage planted sites/rated.toml build/rated
"""

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import Error, Page

import rollcheck.__main__ as rollcheck
from rollcheck import browser
from rollcheck.config import Step


class Film:
    def __init__(self, folder: Path):
        self.folder = folder
        self.started = time.monotonic()
        self.label = "start"
        self.lines: list[dict] = []
        self.shots: list[dict] = []
        self.out = sys.stdout
        self.do_step = browser.do_step

    # Stands in for the screen, so everything printed is kept with its time.
    def write(self, text: str) -> int:
        for line in text.splitlines():
            if line.strip():
                self.lines.append({"at": self.now(), "text": line})
            if line.startswith("Checking "):
                self.label = line.rsplit(": ", 1)[1]
        return self.out.write(text)

    def flush(self) -> None:
        self.out.flush()

    def now(self) -> float:
        return round(time.monotonic() - self.started, 2)

    def step(self, page: Page, url: str, step: Step) -> None:
        if step.click:
            self.shoot(page, step, "before")
        try:
            self.do_step(page, url, step)
        except Exception:
            self.shoot(page, step, "failed")
            raise
        if not step.click:
            self.shoot(page, step, "done")

    def shoot(self, page: Page, step: Step, result: str) -> None:
        """Filming must never change how a check turns out, so a photo that can't be taken is skipped."""
        try:
            box = None
            place = page.locator(step.click or step.inside).first
            if not step.open and place.is_visible():
                place.scroll_into_view_if_needed(timeout=1000)
                box = place.bounding_box(timeout=1000)
            file = f"{self.label}/{len(self.shots):03}.png"
            (self.folder / self.label).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=self.folder / file, animations="disabled")
        except Error:
            return
        self.shots.append(
            {"at": self.now(), "label": self.label, "step": browser.describe(step), "result": result, "box": box, "file": file}
        )

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "film.json").write_text(
            json.dumps({"lines": self.lines, "shots": self.shots}, indent=1, ensure_ascii=False), encoding="utf-8"
        )


def main() -> int:
    film = Film(Path(sys.argv.pop(1)))
    browser.do_step = film.step
    sys.stdout = film
    try:
        return rollcheck.main()
    finally:
        sys.stdout = film.out
        film.save()


if __name__ == "__main__":
    sys.exit(main())
