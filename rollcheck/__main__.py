import argparse
import os
import sys
from pathlib import Path

from .backup import latest_backup
from .build import BuildError, Database, build
from .config import Site, load_site
from .report import annotate, log_tail
from .server import serve
from .shell import WP
from .smoke import smoke
from .update import UpdateError, back_up_and_update, drill, undo

COMMANDS = {
    "build": "build a throwaway copy of a site",
    "smoke": "check that a copy works",
    "update": "back up a copy and update one plugin",
    "undo": "put a copy back to its latest backup",
    "drill": "update and undo every plugin, to prove the undo works",
}


def database_from_env() -> Database:
    missing = [name for name in ("ROLLCHECK_DB_USER", "ROLLCHECK_DB_PASSWORD") if name not in os.environ]
    if missing:
        raise BuildError(f"Set {' and '.join(missing)} first.")
    return Database(user=os.environ["ROLLCHECK_DB_USER"], password=os.environ["ROLLCHECK_DB_PASSWORD"])


def check(site: Site, path: Path, url: str) -> list[str]:
    with serve(path, url, path.parent / f"{path.name}-server.log"):
        return smoke(site, path, url)


def run_command(args: argparse.Namespace, site: Site) -> list[str]:
    """Does what was asked and returns the checks that failed."""
    path = args.path.resolve()
    wp = WP(path)
    if args.command == "build":
        print(f"Building {site.name}", flush=True)
        build(site, path, args.url, database_from_env())
    elif args.command == "smoke":
        print(f"Checking {site.name}", flush=True)
        return check(site, path, args.url)
    elif args.command == "update":
        update = next((update for update in site.updates if update.plugin == args.plugin), None)
        if not update:
            raise UpdateError(f"{args.config} has no update for {args.plugin}.")
        back_up_and_update(wp, update)
        return check(site, path, args.url)
    elif args.command == "undo":
        undo(wp, latest_backup(path))
        return check(site, path, args.url)
    elif args.command == "drill":
        return drill(site, wp, lambda: check(site, path, args.url))
    return []


def main() -> int:
    parser = argparse.ArgumentParser(prog="rollcheck")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in COMMANDS.items():
        command = commands.add_parser(name, help=text)
        command.add_argument("config", type=Path, help="a file in sites/")
        command.add_argument("path", type=Path, help="the copy's folder")
        if name == "update":
            command.add_argument("plugin", help="a plugin listed under updates in the config")
        command.add_argument("--url", default="http://127.0.0.1:8080")
    args = parser.parse_args()
    site = load_site(args.config)

    try:
        return 1 if run_command(args, site) else 0
    except RuntimeError as error:
        message = f"{error}\n{log_tail(args.path)}".strip()
        print(message, file=sys.stderr)
        annotate(f"{site.name}: {message}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
