"""Writes one page a client can read: what was updated, what was undone and why, with photos."""

import base64
from datetime import date
from html import escape
from io import BytesIO
from pathlib import Path

from PIL import Image

from .browser import SIZES, screenshot_name
from .compare import compare, on_canvas
from .config import Page, Site
from .update import Outcome

# How much of the page to show around a change, and the least and most to show at once.
MARGIN = 140
NARROWEST = 640
TALLEST = 1.7  # times the width
WIDEST = 800

STYLE = """
:root { --ink: #1c2321; --soft: #56605d; --line: #d8dedb; --paper: #fff; --good: #1c6b4a; --bad: #a3341f; --look: #875a00 }
* { box-sizing: border-box }
body { margin: 0; background: var(--paper); color: var(--ink); font: 17px/1.55 "Segoe UI", system-ui, -apple-system, Roboto, sans-serif }
main { max-width: 900px; margin: 0 auto; padding: 56px 24px 72px }
h1 { font-size: clamp(30px, 5vw, 42px); line-height: 1.15; letter-spacing: -0.02em; margin: 0; text-wrap: balance }
h2 { font-size: 24px; line-height: 1.25; margin: 56px 0 6px }
h3 { font-size: 19px; line-height: 1.3; margin: 0 }
p { margin: 0 0 12px; max-width: 65ch; overflow-wrap: anywhere }
.date, .versions, .hint, figcaption { color: var(--soft) }
.date { margin: 8px 0 28px }
.note { border: 1px solid var(--line); padding: 12px 16px; margin-bottom: 40px; max-width: none }
.summary { font-size: 21px; line-height: 1.45 }
.versions { font-variant-numeric: tabular-nums; margin: 2px 0 12px }
article { border-top: 1px solid var(--line); padding: 24px 0 8px; margin-top: 18px }
.good { color: var(--good) } .bad { color: var(--bad) } .look { color: var(--look) }
table { border-collapse: collapse; width: 100%; margin-top: 14px }
th, td { border-bottom: 1px solid var(--line); padding: 10px 16px 10px 0; text-align: left; vertical-align: top }
th { font-size: 15px; color: var(--soft); font-weight: 600 }
td { font-variant-numeric: tabular-nums }
ul { margin: 0 0 12px; padding-left: 22px }
.pair { margin: 20px 0 28px }
.pair h4 { font-size: 16px; margin: 0 0 8px }
.pair > div { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; align-items: start }
.pair.phone > div { max-width: 520px }
figure { margin: 0 }
figcaption { font-size: 15px; margin-bottom: 6px }
img { display: block; width: 100%; height: auto; border: 1px solid var(--line) }
@media print { main { padding: 0; max-width: none } .pair, tr, li { break-inside: avoid } h2, h3, h2 + p, .versions { break-after: avoid } }
"""


def write_report(
    site: Site, outcomes: list[Outcome], screens: Path, file: Path, *, note: str = "", today: date | None = None
) -> None:
    today = today or date.today()
    kept = [outcome for outcome in outcomes if outcome.kept]
    undone = [outcome for outcome in outcomes if not outcome.kept]
    to_look_at = [outcome for outcome in kept if outcome.needs_a_look]
    title = f"{site.name} plugin updates"
    parts = [
        f"<h1>{escape(title)}</h1>",
        f'<p class="date">{today.day} {today:%B %Y}</p>',
        f'<p class="summary">{escape(summary(site, kept, undone))}</p>',
        '<p class="hint">These updates were tried on a test copy, not on the live site.</p>',
    ]
    if note:
        parts.insert(0, f'<p class="note">{escape(note)}</p>')
    if to_look_at:
        parts.append('<h2 class="look">Please take a look</h2>')
        parts.append("<p>Nothing broke, but these updates changed how a page looks. If you don't like one, it can be left out.</p>")
        parts += [looks_different(site, outcome, screens) for outcome in to_look_at]
    if undone:
        parts.append('<h2 class="bad">Undone</h2>')
        parts.append("<p>These updates broke something, so the site was put back exactly as it was before each one.</p>")
        parts += [was_undone(site, outcome, screens) for outcome in undone]
    if kept:
        parts.append('<h2 class="good">Updated</h2>')
        parts.append(updated_table(kept))
    parts.append(what_was_checked(site))
    file.write_text(
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n<main>\n"
        + "\n".join(parts)
        + "\n</main>\n</body>\n</html>\n",
        encoding="utf-8",
    )


def summary(site: Site, kept: list[Outcome], undone: list[Outcome]) -> str:
    total = len(kept) + len(undone)
    if not undone:
        text = "The update worked." if total == 1 else f"All {total} updates worked."
    elif not kept:
        text = "The update broke something, so it was undone." if total == 1 else f"All {total} updates broke something, so they were undone."
    else:
        rest = "1 broke something, so it was undone." if len(undone) == 1 else f"{len(undone)} broke something, so they were undone."
        text = f"{len(kept)} of {total} updates worked. {rest}"
    return f"{text} {site.name} passes every check."


def looks_different(site: Site, outcome: Outcome, screens: Path) -> str:
    return (
        f"<article><h3>{escape(outcome.title)}</h3>"
        f'<p class="versions">{escape(outcome.before)} to {escape(outcome.to)}</p>{photos(site, outcome, screens)}</article>'
    )


def was_undone(site: Site, outcome: Outcome, screens: Path) -> str:
    names = plain_names(site, outcome.failures)
    failed = f"<p>What failed: {escape(', '.join(names))}.</p>" if names else ""
    cause = capital(outcome.cause.replace(f"{outcome.plugin} {outcome.to}", "this version"))
    return (
        f"<article><h3>{escape(outcome.title)}</h3>"
        f'<p class="versions">Still at {escape(outcome.before)}. {escape(outcome.to)} was undone.</p>'
        f"<p>{escape(cause)}.</p>{failed}{photos(site, outcome, screens)}</article>"
    )


def updated_table(kept: list[Outcome]) -> str:
    rows = "".join(
        f"<tr><td>{escape(outcome.title)}</td><td>{escape(outcome.before)}</td><td>{escape(outcome.to)}</td></tr>" for outcome in kept
    )
    return f"<table><thead><tr><th>Plugin</th><th>From</th><th>To</th></tr></thead><tbody>{rows}</tbody></table>"


def what_was_checked(site: Site) -> str:
    items = [f"{capital(task.name)}, the way a customer would" for task in site.tasks]
    items += [f"{page_name(page)}, on a computer and a phone" for page in site.pages]
    items.append("The error log, for crashes")
    listed = "".join(f"<li>{escape(item)}</li>" for item in items)
    return f"<h2>What was checked</h2><p>Before the first update and after every one:</p><ul>{listed}</ul>"


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def page_name(page: Page) -> str:
    return page.name or page.path


def plain_names(site: Site, failures: dict[str, str]) -> list[str]:
    """The checks that failed, as a client would say them, each once."""
    plain = {f"task: {task.name}": capital(task.name) for task in site.tasks}
    for page in site.pages:
        plain[f"page {page.path}"] = page_name(page)
        plain |= {f"photo of {page.path} on a {size}": page_name(page) for size in SIZES}
    # A crash is already the reason given, so it isn't listed again.
    return list(dict.fromkeys(plain.get(name, capital(name)) for name in failures if name != "no fatal PHP errors"))


def photos(site: Site, outcome: Outcome, screens: Path) -> str:
    pairs = []
    for page in site.pages:
        for size in SIZES:
            name = screenshot_name(page, size)
            if f"looks the same: {name}" not in outcome.needs_a_look:
                continue
            before, after = screens / outcome.baseline / name, screens / outcome.label / name
            if not before.exists() or not after.exists():
                continue
            device = "computer" if size == "desktop" else size
            figures = "".join(
                f'<figure><figcaption>{when}</figcaption><img src="{source}" alt="{escape(page_name(page))} on a {device}, {when.lower()} the update"></figure>'
                for when, source in zip(("Before", "After"), closeups(before, after), strict=True)
            )
            pairs.append(f'<div class="pair {size}"><h4>{escape(page_name(page))} on a {device}</h4><div>{figures}</div></div>')
    return "".join(pairs)


def closeups(before: Path, after: Path) -> tuple[str, str]:
    """The same part of both photos, around what changed."""
    box = compare(before, after).box
    with Image.open(before) as first, Image.open(after) as second:
        old, new = first.convert("RGB"), second.convert("RGB")
    size = (max(old.width, new.width), max(old.height, new.height))
    left, top, right, bottom = around(box or (0, 0, *size), size)
    images = []
    for image in (old, new):
        # A short page ends where it ends, unless the change is entirely below it.
        end = min(bottom, image.height) if image.height > top else bottom
        images.append(embedded(on_canvas(image, size).crop((left, top, right, end))))
    return tuple(images)


def around(box: tuple[int, int, int, int], size: tuple[int, int]) -> tuple[int, int, int, int]:
    """The part of the page to show: close enough to see a small change, but never a sliver."""
    left, right = max(0, box[0] - MARGIN), min(size[0], box[2] + MARGIN)
    missing = min(NARROWEST, size[0]) - (right - left)
    if missing > 0:
        left = min(max(0, left - missing // 2), size[0] - min(NARROWEST, size[0]))
        right = left + min(NARROWEST, size[0])
    top = max(0, box[1] - MARGIN)
    return left, top, right, min(size[1], box[3] + MARGIN, top + round((right - left) * TALLEST))


def embedded(image: Image.Image) -> str:
    # Inside the page, so the report is one file that can be emailed.
    if image.width > WIDEST:
        image = image.resize((WIDEST, round(image.height * WIDEST / image.width)), Image.Resampling.LANCZOS)
    data = BytesIO()
    image.save(data, "WEBP", quality=82)
    return f"data:image/webp;base64,{base64.b64encode(data.getvalue()).decode()}"
