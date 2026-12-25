"""Updates one plugin to a fixed version, and practises undoing it."""

import json
from collections.abc import Callable
from pathlib import Path

from .backup import Backup, backups_folder, create_backup, restore
from .config import Site, Update
from .fingerprint import differences, query, take_fingerprint
from .report import annotate, log_size
from .shell import WP, retry


class UpdateError(RuntimeError):
    pass


def installed_version(wp: WP, plugin: str) -> str:
    details = json.loads(wp("plugin", "get", plugin, "--fields=version,status", "--format=json"))
    if details["status"] != "active":
        raise UpdateError(f"{plugin} is {details['status']}, not active.")
    return details["version"]


def back_up_and_update(wp: WP, update: Update) -> Backup:
    before = installed_version(wp, update.plugin)
    if before == update.to:
        raise UpdateError(f"{update.plugin} is already at {update.to}.")
    backup = create_backup(wp, update.plugin, before)
    print(f"  backed up to {backups_folder(wp.path).name}/{backup.folder.name}", flush=True)

    retry(lambda: wp("plugin", "update", update.plugin, f"--version={update.to}"))
    if update.database:
        wp(*update.database)

    # A command that says it worked isn't proof, so ask WordPress what's installed.
    after = installed_version(wp, update.plugin)
    if after != update.to:
        raise UpdateError(f"{update.plugin} is at {after} after updating, not {update.to}.")
    print(f"  {update.plugin} {before} -> {after}", flush=True)
    return backup


def undo(wp: WP, backup: Backup) -> None:
    restore(wp, backup)
    version = installed_version(wp, backup.plugin)
    if version != backup.version:
        raise UpdateError(f"{backup.plugin} is at {version} after the undo, not {backup.version}.")
    print(f"  {backup.plugin} is back at {version}, and the site matches its backup", flush=True)


def check_before(check: Callable[..., list[str]]) -> None:
    failures = check("before")
    if failures:
        raise UpdateError(f"The site already has problems, so it won't be updated: {', '.join(failures)}")


def drill(site: Site, wp: WP, check: Callable[..., list[str]]) -> list[str]:
    """Updates and undoes each plugin in turn, with extra damage added on purpose."""
    failures = []
    check_before(check)
    # Letters and an emoji that a badly encoded backup would lose.
    wp("option", "update", "rollcheck_probe", "Māori, naïve, 🦺")

    for update in site.updates:
        print(f"{site.name}: {update.plugin}", flush=True)
        since = log_size(wp.path)
        backup = back_up_and_update(wp, update)
        found = check(f"{update.plugin}-updated", baseline="before", since=since, must_match=False)
        failures += [f"{name} after updating {update.plugin}" for name in found]
        look_updated, to_look_at = check.largest_change, len(check.needs_a_look)

        damage(wp, update.plugin)
        now = take_fingerprint(wp)
        files = differences(backup.fingerprint.files, now.files)
        tables = differences(backup.fingerprint.tables, now.tables)
        if not files or not tables:
            raise UpdateError("Nothing changed, so an undo would prove nothing.")
        print(f"  changed {len(files)} files and folders, and {len(tables)} tables", flush=True)

        undo(wp, backup)
        found = check(f"{update.plugin}-undone", baseline="before")
        failures += [f"{name} after undoing {update.plugin}" for name in found]
        annotate(
            f"{site.name}: {update.plugin} {backup.version} -> {update.to} and back. "
            f"{len(files)} files and folders and {len(tables)} tables had changed, and all match the backup again. "
            f"Largest visual change: {look_updated:.3%} updated ({to_look_at} photos need a look), {check.largest_change:.3%} undone.",
            level="notice",
        )
    return failures


def damage(wp: WP, plugin: str) -> None:
    """The kinds of mess an update can leave: files and tables added, changed and removed."""
    folder = wp.path / "wp-content/plugins" / plugin
    stray = wp.path / "wp-content/uploads/rollcheck-stray/deep"
    stray.mkdir(parents=True)
    (stray / "stray.txt").write_text("left behind", encoding="utf-8")
    (folder / "stray.php").write_text("<?php\n", encoding="utf-8")
    main = main_file(folder)
    main.write_bytes(main.read_bytes() + b"\n// changed\n")
    (folder / "readme.txt").unlink()
    query(
        wp,
        "CREATE TABLE rollcheck_leftover (id INT); "
        "INSERT INTO rollcheck_leftover VALUES (1); "
        "DELETE FROM wp_options WHERE option_name = 'rollcheck_probe'; "
        "DROP TABLE wp_commentmeta;",
    )


def main_file(folder: Path) -> Path:
    for path in sorted(folder.glob("*.php")):
        if b"Plugin Name:" in path.read_bytes()[:8192]:
            return path
    raise UpdateError(f"{folder.name} has no main plugin file.")
