import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit


@contextmanager
def serve(path: Path, url: str, log: Path, timeout: float = 60) -> Iterator[None]:
    """Serves the site with PHP's own web server for as long as the block runs."""
    address = urlsplit(url)
    command = ["wp", f"--path={path.resolve()}", "server", f"--host={address.hostname}", f"--port={address.port}"]
    # WordPress sometimes requests its own pages, which needs a second worker.
    env = {**os.environ, "PHP_CLI_SERVER_WORKERS": "4"}
    with log.open("a", encoding="utf-8") as output:
        process = subprocess.Popen(
            command, env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=output, start_new_session=True
        )
        try:
            wait_until_up(url, process, log, timeout)
            yield
        finally:
            stop(process, address.hostname, address.port)


def wait_until_up(url: str, process: subprocess.Popen, log: Path, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"The web server stopped: {log.read_text(encoding='utf-8')}")
        try:
            urllib.request.urlopen(url, timeout=timeout).close()
            return
        except urllib.error.HTTPError:
            return  # It answered. Whether the answer is right is for the checks.
        except OSError:
            time.sleep(0.5)
    raise RuntimeError(f"The web server didn't answer within {timeout:.0f} seconds.")


def stop(process: subprocess.Popen, host: str, port: int) -> None:
    # WP-CLI starts PHP, which starts workers, so the whole group has to stop.
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    process.wait(timeout=10)
    # The workers can outlive WP-CLI by a moment and keep the port busy.
    for _ in range(50):
        try:
            socket.create_connection((host, port), timeout=1).close()
        except OSError:
            return
        time.sleep(0.2)
    raise RuntimeError(f"Something is still using port {port}.")
