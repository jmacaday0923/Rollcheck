import argparse
import os
import sys
from pathlib import Path

from .build import BuildError, Database, build
from .config import load_site
from .report import annotate, log_tail
from .server import serve
from .smoke import smoke


def database_from_env() -> Database:
    missing = [name for name in ("ROLLCHECK_DB_USER", "ROLLCHECK_DB_PASSWORD") if name not in os.environ]
    if missing:
        raise BuildError(f"Set {' and '.join(missing)} first.")
    return Database(user=os.environ["ROLLCHECK_DB_USER"], password=os.environ["ROLLCHECK_DB_PASSWORD"])


def main() -> int:
    parser = argparse.ArgumentParser(prog="rollcheck")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in {
        "build": "build a throwaway copy of a site",
        "smoke": "check that a built copy works",
    }.items():
        command = commands.add_parser(name, help=text)
        command.add_argument("config", type=Path, help="a file in sites/")
        command.add_argument("path", type=Path, help="the copy's folder")
        command.add_argument("--url", default="http://127.0.0.1:8080")
    args = parser.parse_args()
    site = load_site(args.config)

    try:
        if args.command == "build":
            print(f"Building {site.name}", flush=True)
            build(site, args.path, args.url, database_from_env())
            return 0

        print(f"Checking {site.name}", flush=True)
        log = args.path.resolve().parent / f"{args.path.name}-server.log"
        with serve(args.path, args.url, log):
            failures = smoke(site, args.path, args.url)
        return 1 if failures else 0
    except RuntimeError as error:
        message = f"{error}\n{log_tail(args.path)}".strip()
        print(message, file=sys.stderr)
        annotate(f"{site.name}: {message}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
