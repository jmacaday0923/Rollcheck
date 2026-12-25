"""Turns the footage of one bad update into a short video. Needs ffmpeg.

python -m film.edit build/footage build/rated-report.html docs/rollcheck.mp4
"""

import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import Browser

from rollcheck.browser import open_browser

PLUGIN, TITLE = "quick-enquiry", "Quick Enquiry"
# The last check before the update, with the store working.
BEFORE = "cart-notes-undone"
FRAMES = 30


class Timeline:
    def __init__(self, footage: Path):
        self.footage = footage
        film = json.loads((footage / "film.json").read_text(encoding="utf-8"))
        # Notices are for the GitHub run page and repeat what's already printed.
        self.printed = [line["text"] for line in film["lines"] if not line["text"].startswith("::")]
        self.shots = film["shots"]
        self.t = 0.0
        self.events: list[dict] = []
        self.pointer = (1000, 780)

    def add(self, kind: str, **details) -> None:
        self.events.append({"t": round(self.t, 3), "kind": kind, **details})

    def wait(self, seconds: float) -> None:
        self.t += seconds

    def say(self, text: str, tone: str = "") -> None:
        self.add("say", text=text, tone=tone)

    def shot(self, label: str, step: str, result: str = "done") -> dict:
        return next(shot for shot in self.shots if (shot["label"], shot["result"]) == (label, result) and step in shot["step"])

    def photo(self, shot: dict, address: str) -> None:
        self.add("mark")
        self.add("photo", src=(self.footage / shot["file"]).resolve().as_uri(), address=address)

    def move(self, box: dict, seconds: float = 0.8) -> None:
        to = (box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.6)
        self.add("move", **{"from": self.pointer, "to": to, "long": seconds})
        self.pointer = to
        self.wait(seconds)

    def section(self, start: str, end: str) -> list[str]:
        """What was printed from the line that starts with `start` up to the one that starts with `end`."""
        first = next(i for i, line in enumerate(self.printed) if line.startswith(start))
        last = next((i for i in range(first + 1, len(self.printed)) if self.printed[i].startswith(end)), len(self.printed))
        return self.printed[first:last]

    def lines(self, lines: list[str], every: float) -> None:
        for line in lines:
            self.add("line", text=line)
            self.wait(every)

    def buy(self, label: str, pause: float) -> None:
        """Adds to the cart, then looks in it."""
        self.photo(self.shot(label, "open /product"), "Product page")
        self.wait(pause)
        self.move(self.shot(label, "click", "before")["box"])
        self.add("click")
        self.wait(0.35)
        added = self.shot(label, "Added to your cart")
        self.photo(added, "Product page")
        self.wait(pause)
        self.add("move")
        cart = self.shot(label, "$9.50")
        self.photo(cart, "Cart page")
        self.add("mark", box=cart["box"], tone="good")
        self.wait(pause)


def story(footage: Path, article: Path) -> Timeline:
    film = Timeline(footage)

    film.say("Before the update, a customer can add to the cart.")
    film.buy(BEFORE, pause=1.5)
    film.lines(film.section(f"Checking Rated: {BEFORE}", "  largest")[1:], 0.06)
    film.wait(1)

    film.say("Rollcheck backs up the site, then updates one plugin.")
    film.add("clear")
    film.wait(0.8)
    film.lines(film.section(f"Rated: {PLUGIN}", "Checking"), 1.2)
    film.wait(1)

    film.say("It tries to buy again. The page loads, but the button is gone.", "bad")
    checked = film.section(f"Checking Rated: {PLUGIN}-updated", f"  {PLUGIN} is back")
    film.lines(checked[:1], 0.4)
    film.photo(film.shot(f"{PLUGIN}-updated", "click", "failed"), "Product page")
    film.wait(1)
    button = film.shot(BEFORE, "click", "before")["box"]
    film.pointer = (1000, 780)
    film.move(button)
    film.add("mark", box=button, tone="bad")
    film.wait(0.8)
    film.lines(checked[1:2], 3)
    film.lines(checked[2:], 0.06)
    film.wait(1.2)

    film.say("Customers can't buy, so Rollcheck undoes the update.")
    film.add("clear")
    film.wait(0.8)
    film.lines(film.section(f"  {PLUGIN} is back", "Checking"), 2.6)

    film.say("It checks once more. The button is back, and the cart works.", "good")
    film.add("move")
    checked = film.section(f"Checking Rated: {PLUGIN}-undone", "Rated:")
    film.lines(checked[:1], 0.3)
    film.pointer = (1000, 780)
    film.buy(f"{PLUGIN}-undone", pause=1.1)
    film.lines(checked[1:], 0.06)
    film.wait(1.2)

    film.say("The client gets a report that shows what happened.")
    film.add("report", src=article.resolve().as_uri())
    film.wait(5)
    film.add("end")
    film.wait(5)
    return film


def photograph_report(browser: Browser, report: Path, file: Path) -> None:
    page = browser.new_page(viewport={"width": 1100, "height": 900}, device_scale_factor=2)
    page.goto(report.resolve().as_uri())
    page.locator("article", has=page.locator("h3", has_text=TITLE)).screenshot(path=file)
    page.close()


def render(browser: Browser, film: Timeline, video: Path) -> None:
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    page.goto((Path(__file__).parent / "stage.html").resolve().as_uri())
    page.evaluate("(events) => load(events)", film.events)
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "png", "-framerate", str(FRAMES), "-i", "-"]
    # Plays everywhere, and starts before it has all downloaded.
    command += ["-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        seen, frame = None, b""
        for number in range(round(film.t * FRAMES)):
            now = page.evaluate("(t) => draw(t)", number / FRAMES)
            if now != seen:
                seen, frame = now, page.screenshot()
            encoder.stdin.write(frame)
    if encoder.returncode:
        raise SystemExit("ffmpeg couldn't make the video.")


def main() -> None:
    footage, report, video = map(Path, sys.argv[1:4])
    article = footage / "report.png"
    with open_browser() as browser:
        photograph_report(browser, report, article)
        film = story(footage, article)
        render(browser, film, video)
    print(f"{video}: {film.t:.0f} seconds, {video.stat().st_size / 1_000_000:.1f} MB")


if __name__ == "__main__":
    main()
