import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

Runner = Callable[..., str]


class CommandError(RuntimeError):
    pass


def run(args: list[str], *, stdin: str | None = None) -> str:
    # Empty input by default, so an unexpected question fails instead of waiting forever.
    result = subprocess.run(args, input=stdin or "", capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        output = (result.stderr + result.stdout).strip()
        raise CommandError(f"{' '.join(args)}\nexited with {result.returncode}: {output}")
    if result.stderr.strip():
        print(result.stderr.strip(), file=sys.stderr, flush=True)
    return result.stdout


def retry(action: Callable[[], str], attempts: int = 3, wait: float = 5) -> str:
    """For downloads, which can fail for reasons that have nothing to do with the site."""
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except CommandError:
            if attempt == attempts:
                raise
            time.sleep(wait * attempt)
    raise ValueError("attempts must be at least 1")


class WP:
    """WP-CLI, pointed at one site."""

    def __init__(self, path: Path, runner: Runner = run):
        self.path = path
        self.runner = runner

    def __call__(self, *args: str, stdin: str | None = None) -> str:
        # By default WP-CLI runs plugin and theme commands as wp-admin requests. A plugin's
        # welcome page redirect then ends the command early, and it still reports success.
        return self.runner(["wp", f"--path={self.path}", "--context=cli", "--no-color", *args], stdin=stdin).strip()
