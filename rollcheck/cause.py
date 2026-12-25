"""Says in one sentence why an update was undone."""

import re
from pathlib import Path

CRASH = re.compile(
    r"PHP (?:Fatal|Parse|Recoverable fatal) error:\s+(?:Uncaught )?(?P<what>.*?) in (?P<file>/.*?\.php)"
    r"(?::| on line )(?P<line>\d+)"
)
OWNER = re.compile(r"wp-content/(?:plugins|themes)/(?P<owner>[^/]+)/(?P<file>.+)")


def find_cause(path: Path, plugin: str, version: str, failures: dict[str, str], since: int) -> str:
    crash = first_crash(path, since)
    if crash:
        what, owner, place = crash
        if owner == plugin:
            return f"{plugin} {version} crashes: {what} ({place})"
        return f"{owner} crashes with {plugin} {version}: {what} ({place})"
    # What a customer can't do says more than which page or photo is wrong.
    name = next((name for name in failures if name.startswith("task: ")), next(iter(failures)))
    if name.startswith("task: "):
        return f"with {plugin} {version}, a customer can't finish \"{name.removeprefix('task: ')}\": {failures[name]}"
    return f"with {plugin} {version}, this check fails: {name}: {failures[name]}"


def first_crash(path: Path, since: int) -> tuple[str, str, str] | None:
    """What went wrong, whose code it was in, and where."""
    log = path / "wp-content/debug.log"
    if not log.exists():
        return None
    match = CRASH.search(log.read_bytes()[since:].decode("utf-8", "replace"))
    if not match:
        return None
    owner = OWNER.search(match["file"])
    name, file = (owner["owner"], owner["file"]) if owner else ("WordPress", Path(match["file"]).name)
    return match["what"], name, f"{file} line {match['line']}"
