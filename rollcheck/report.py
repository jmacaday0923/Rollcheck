import os
from pathlib import Path


def annotate(message: str) -> None:
    """Shows a failure on the GitHub run page, where nobody has to sign in to read it."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    escaped = message[:3000].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::error::{escaped}", flush=True)


def log_tail(path: Path, lines: int = 8) -> str:
    log = path / "wp-content/debug.log"
    if not log.exists():
        return ""
    return "\n".join(["Last lines of debug.log:", *log.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]])
