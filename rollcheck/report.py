import os
import re
from collections.abc import Callable
from pathlib import Path

STACK_FRAME = re.compile(r"PHP +(\d+\.|Stack trace:)|^#\d+ ")


class CheckFailed(Exception):
    pass


def run_checks(site: str, checks: list[tuple[str, Callable[[], None]]], level: str = "error") -> dict[str, str]:
    """Runs every check, even after one fails, and returns the names of those that did, with the reason."""
    failures = {}
    for name, check in checks:
        try:
            check()
            print(f"  pass  {name}", flush=True)
        except (CheckFailed, OSError, ValueError, KeyError) as error:
            print(f"  {'LOOK' if level == 'warning' else 'FAIL'}  {name}: {error}", flush=True)
            annotate(f"{site}, {name}: {error}", level)
            failures[name] = str(error)
    return failures


def log_size(path: Path) -> int:
    log = path / "wp-content/debug.log"
    return log.stat().st_size if log.exists() else 0


def annotate(message: str, level: str = "error") -> None:
    """Shows a result on the GitHub run page, where nobody has to sign in to read it. No level keeps it quiet."""
    if not level or os.environ.get("GITHUB_ACTIONS") != "true":
        return
    escaped = message[:3000].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::{level}::{escaped}", flush=True)


def log_tail(path: Path, lines: int = 8) -> str:
    log = path / "wp-content/debug.log"
    if not log.exists():
        return ""
    text = log.read_text(encoding="utf-8", errors="replace")
    messages = [line for line in text.splitlines() if not STACK_FRAME.search(line)]
    return "\n".join(["Last lines of debug.log:", *messages[-lines:]])
