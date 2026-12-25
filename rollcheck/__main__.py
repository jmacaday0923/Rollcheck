import argparse
import os
import sys
from pathlib import Path

from .backup import latest_backup
from .build import BuildError, Database, build
from .checks import Checker, steady
from .client_report import write_report
from .config import Site, load_site
from .planted import plant
from .report import annotate, log_tail
from .shell import WP
from .update import UpdateError, check_before, drill, undo, update_all

COMMANDS = {
    "build": "build a throwaway copy of a site",
    "check": "check that a copy works",
    "steady": "check a copy again and again, to look for false alarms",
    "update": "update a copy one plugin at a time, and undo any update that breaks it",
    "undo": "put a copy back to its latest backup",
    "drill": "update and undo every plugin, to prove the undo works",
    "planted": "update to plugins that break on purpose, to prove they're caught",
}


def database_from_env() -> Database:
    missing = [name for name in ("ROLLCHECK_DB_USER", "ROLLCHECK_DB_PASSWORD") if name not in os.environ]
    if missing:
        raise BuildError(f"Set {' and '.join(missing)} first.")
    return Database(user=os.environ["ROLLCHECK_DB_USER"], password=os.environ["ROLLCHECK_DB_PASSWORD"])


def run_command(args: argparse.Namespace, site: Site) -> list[str] | dict[str, str]:
    """Does what was asked and returns anything that failed."""
    path = args.path.resolve()
    wp = WP(path)
    check = Checker(site, path, args.url)
    if args.command == "build":
        print(f"Building {site.name}", flush=True)
        build(site, path, args.url, database_from_env())
    elif args.command == "check":
        return check("now")
    elif args.command == "steady":
        return steady(check, args.times)
    elif args.command == "update":
        updates = [update for update in site.updates if args.plugin in (None, update.plugin)]
        if not updates:
            raise UpdateError(f"{args.config} has no update for {args.plugin or 'any plugin'}.")
        check_before(check)
        outcomes = update_all(site, wp, check, updates)
        print(f"{site.name}, all done:", *outcomes, sep="\n  ", flush=True)
        write_report(site, outcomes, check.screens, check.report)
        print(f"Report: {check.report}", flush=True)
        return [outcome.plugin for outcome in outcomes if not outcome.kept]
    elif args.command == "undo":
        undo(wp, latest_backup(path))
        return check("undone", baseline="before")
    elif args.command == "drill":
        return drill(site, wp, check)
    elif args.command == "planted":
        return plant(site, wp, check)
    return []


def main() -> int:
    parser = argparse.ArgumentParser(prog="rollcheck")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in COMMANDS.items():
        command = commands.add_parser(name, help=text)
        command.add_argument("config", type=Path, help="a file in sites/")
        command.add_argument("path", type=Path, help="the copy's folder")
        if name == "update":
            command.add_argument("plugin", nargs="?", help="only this one, listed under updates in the config")
        if name == "steady":
            command.add_argument("--times", type=int, default=5)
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
