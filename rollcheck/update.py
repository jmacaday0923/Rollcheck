"""Updates one plugin to a fixed version, and practises undoing it."""

import json
import tempfile
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path

from .backup import Backup, backups_folder, create_backup, restore
from .cause import find_cause
from .config import Site, Update
from .fingerprint import differences, query, take_fingerprint
from .report import annotate, log_size
from .shell import WP, retry


class UpdateError(RuntimeError):
    pass


@dataclass(frozen=True)
class Outcome:
    plugin: str
    before: str
    to: str
    kept: bool
    failures: dict[str, str] = field(default_factory=dict)
    cause: str = ""
    needs_a_look: dict[str, str] = field(default_factory=dict)
    title: str = ""
    baseline: str = ""

    @property
    def label(self) -> str:
        """The check that ran right after the update."""
        return f"{self.plugin}-updated"

    def __str__(self) -> str:
        if not self.kept:
            return f"undone, {self.plugin} is still at {self.before}, because {self.cause}"
        look = f", but {len(self.needs_a_look)} photos need a look" if self.needs_a_look else ""
        return f"kept, {self.plugin} {self.before} -> {self.to}{look}"


def installed_version(wp: WP, plugin: str) -> str:
    details = json.loads(wp("plugin", "get", plugin, "--fields=version,status", "--format=json"))
    if details["status"] != "active":
        raise UpdateError(f"{plugin} is {details['status']}, not active.")
    return details["version"]


def plugin_title(wp: WP, plugin: str) -> str:
    return unescape(wp("plugin", "get", plugin, "--field=title"))


def back_up(wp: WP, update: Update) -> Backup:
    before = installed_version(wp, update.plugin)
    if before == update.to:
        raise UpdateError(f"{update.plugin} is already at {update.to}.")
    backup = create_backup(wp, update.plugin, before)
    print(f"  backed up to {backups_folder(wp.path).name}/{backup.folder.name}", flush=True)
    return backup


def install(wp: WP, update: Update, before: str) -> None:
    if update.package:
        with packed(update.package, update.plugin) as package:
            wp("plugin", "install", str(package), "--force")
    else:
        retry(lambda: wp("plugin", "update", update.plugin, f"--version={update.to}"))
    if update.database:
        wp(*update.database)

    # A command that says it worked isn't proof, so ask WordPress what's installed.
    after = installed_version(wp, update.plugin)
    if after != update.to:
        raise UpdateError(f"{update.plugin} is at {after} after updating, not {update.to}.")
    print(f"  {update.plugin} {before} -> {after}", flush=True)


@contextmanager
def packed(folder: Path, plugin: str) -> Iterator[Path]:
    """The plugin as a zip, which is how WordPress takes an update that isn't from its own directory."""
    with tempfile.TemporaryDirectory() as temporary:
        package = Path(temporary) / f"{plugin}.zip"
        with zipfile.ZipFile(package, "w") as archive:
            for file in sorted(folder.rglob("*")):
                archive.write(file, Path(plugin) / file.relative_to(folder))
        yield package


def back_up_and_update(wp: WP, update: Update) -> Backup:
    backup = back_up(wp, update)
    install(wp, update, backup.version)
    return backup


def update_safely(site: Site, wp: WP, check: Callable[..., dict[str, str]], update: Update, baseline: str) -> Outcome:
    """Updates one plugin and keeps it only if every check still passes. `baseline` is the last good check."""
    print(f"{site.name}: {update.plugin}", flush=True)
    since = log_size(wp.path)
    title = plugin_title(wp, update.plugin)
    backup = back_up(wp, update)
    look: dict[str, str] = {}
    try:
        install(wp, update, backup.version)
        failures = check(f"{update.plugin}-updated", baseline=baseline, since=since, must_match=False)
        look = check.needs_a_look
    except Exception as error:
        # An update that can't be finished or checked isn't safe to keep.
        failures = {"finishing the update": str(error)}
    if not failures:
        outcome = Outcome(update.plugin, backup.version, update.to, True, needs_a_look=look, title=title, baseline=baseline)
        annotate(f"{site.name}: {outcome}", level="notice")
        return outcome

    cause = find_cause(wp.path, update.plugin, update.to, failures, since)
    undo(wp, backup)
    # The same checks passing again without the update is what proves the update was the cause.
    left = check(f"{update.plugin}-undone", baseline=baseline)
    if left:
        raise UpdateError(
            f"{update.plugin} was undone because {cause}. The site still has problems, "
            f"so the update may not be the cause: {', '.join(left)}"
        )
    outcome = Outcome(update.plugin, backup.version, update.to, False, failures, cause, look, title, baseline)
    annotate(f"{site.name}: {outcome}", level="notice")
    return outcome


def update_all(
    site: Site, wp: WP, check: Callable[..., dict[str, str]], updates: list[Update], baseline: str = "before"
) -> list[Outcome]:
    outcomes = []
    for update in updates:
        outcomes.append(update_safely(site, wp, check, update, baseline))
        if outcomes[-1].kept:
            # The next update is compared with how the site looks now.
            baseline = outcomes[-1].label
    return outcomes


def undo(wp: WP, backup: Backup) -> None:
    restore(wp, backup)
    version = installed_version(wp, backup.plugin)
    if version != backup.version:
        raise UpdateError(f"{backup.plugin} is at {version} after the undo, not {backup.version}.")
    print(f"  {backup.plugin} is back at {version}, and the site matches its backup", flush=True)


def check_before(check: Callable[..., dict[str, str]]) -> None:
    failures = check("before")
    if failures:
        raise UpdateError(f"The site already has problems, so it won't be updated: {', '.join(failures)}")


def drill(site: Site, wp: WP, check: Callable[..., dict[str, str]]) -> list[str]:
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
