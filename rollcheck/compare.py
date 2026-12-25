"""Compares two photos of the same page."""

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops

# How far a colour may drift before a pixel counts as changed, out of 255.
COLOUR_DRIFT = 24
# How much of a page may change before it counts as looking different.
ALLOWED_SHARE = 0.001


@dataclass(frozen=True)
class Comparison:
    share: float
    box: tuple[int, int, int, int] | None
    heights: tuple[int, int]

    @property
    def looks_different(self) -> bool:
        return self.share > ALLOWED_SHARE

    def __str__(self) -> str:
        text = f"{self.share:.2%} of the page changed"
        if self.box:
            left, top, right, bottom = self.box
            text += f", between {left},{top} and {right},{bottom}"
        if self.heights[0] != self.heights[1]:
            text += f", and its height went from {self.heights[0]} to {self.heights[1]}"
        return text


def compare(before: Path, after: Path, marked: Path | None = None) -> Comparison:
    """Measures what changed. If it looks different, saves the new photo with the changes in red."""
    with Image.open(before) as first, Image.open(after) as second:
        old, new = first.convert("RGB"), second.convert("RGB")
    size = (max(old.width, new.width), max(old.height, new.height))
    old_full, new_full = on_canvas(old, size), on_canvas(new, size)

    red, green, blue = ImageChops.difference(old_full, new_full).split()
    largest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    changed = largest.point(lambda drift: 255 if drift > COLOUR_DRIFT else 0)
    # A page that got longer or shorter has changed there, whatever the colour.
    shorter = min(old.height, new.height)
    if shorter < size[1]:
        changed.paste(255, (0, shorter, size[0], size[1]))

    share = changed.histogram()[255] / (size[0] * size[1])
    result = Comparison(share, changed.getbbox(), (old.height, new.height))
    if marked and result.looks_different:
        marked.parent.mkdir(parents=True, exist_ok=True)
        new_full.paste((255, 0, 0), mask=changed.point(lambda value: value // 2))
        new_full.save(marked)
    return result


def on_canvas(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    canvas = Image.new("RGB", size, "white")
    canvas.paste(image, (0, 0))
    return canvas
