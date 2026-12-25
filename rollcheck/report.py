import os
import re
from pathlib import Path

STACK_FRAME = re.compile(r"PHP +(\d+\.|Stack trace:)|^#\d+ ")


def annotate(message: str, level: str = "error") -> None:
    """Shows a result on the GitHub run page, where nobody has to sign in to read it."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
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
