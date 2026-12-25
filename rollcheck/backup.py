"""Backs up a whole site and puts it back exactly as it was."""

import json
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .fingerprint import (
    FOLDER,
    KEEP,
    Fingerprint,
    differences,
    first_difference,
    hash_file,
    read_files,
    read_tables,
    take_fingerprint,
)
from .shell import WP, CommandError

COPY_MARK = "ROLLCHECK_COPY"


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True)
class Backup:
    folder: Path
    plugin: str
    version: str
    database_hash: str
    fingerprint: Fingerprint

    @property
    def files(self) -> Path:
        return self.folder / "files"

    @property
    def database(self) -> Path:
        return self.folder / "database.sql"


def require_copy(wp: WP) -> None:
    """Putting back an old database would erase a live store's newest orders."""
    try:
        wp("config", "has", COPY_MARK)
    except CommandError as error:
        raise BackupError(f"{wp.path} wasn't built by Rollcheck, so it won't be changed.") from error


def backups_folder(path: Path) -> Path:
    # Beside the site, not inside it, so a web visitor can never download one.
    return path.parent / f"{path.name}-backups"


def create_backup(wp: WP, plugin: str, version: str) -> Backup:
    require_copy(wp)
    folder = backups_folder(wp.path) / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{plugin}"
    folder.mkdir(parents=True)
    database = folder / "database.sql"
    shutil.copytree(wp.path, folder / "files", ignore=ignore_kept(wp.path))
    wp("db", "export", str(database))

    backup = Backup(folder, plugin, version, hash_file(database), take_fingerprint(wp))
    lost = differences(backup.fingerprint.files, read_files(backup.files))
    if lost:
        raise BackupError(f"The backup doesn't match the site: {summary(lost)}")

    # Written last, so a backup that stopped part way is never used.
    details = {**asdict(backup), "folder": None}
    (folder / "backup.json").write_text(json.dumps(details), encoding="utf-8")
    return backup


def ignore_kept(root: Path):
    return lambda folder, names: [name for name in names if (Path(folder) / name).relative_to(root).as_posix() in KEEP]


def load_backup(folder: Path) -> Backup:
    details = json.loads((folder / "backup.json").read_text(encoding="utf-8"))
    details["fingerprint"] = Fingerprint(**details["fingerprint"])
    return Backup(**{**details, "folder": folder})


def latest_backup(path: Path) -> Backup:
    finished = sorted(backups_folder(path).glob("*/backup.json"))
    if not finished:
        raise BackupError(f"There are no backups of {path}.")
    return load_backup(finished[-1].parent)


def restore(wp: WP, backup: Backup) -> None:
    require_copy(wp)
    # Check the backup before touching the site. A bad one must not replace anything.
    damaged = differences(backup.fingerprint.files, read_files(backup.files))
    if not backup.database.exists() or hash_file(backup.database) != backup.database_hash:
        damaged.append(backup.database.name)
    if damaged:
        raise BackupError(f"The backup has changed since it was made: {summary(damaged)}")

    restore_files(wp.path, backup)
    # A reset first, because importing alone leaves behind any table the update added.
    wp("db", "reset", "--yes")
    wp("db", "import", str(backup.database))

    left = differences(backup.fingerprint.files, read_files(wp.path))
    before, after = backup.fingerprint.tables, read_tables(wp)
    left += [
        f"table {name} ({first_difference(before.get(name, ''), after.get(name, ''))})"
        for name in differences(before, after)
    ]
    if left:
        raise BackupError(f"The restored site doesn't match its backup: {summary(left)}")


def restore_files(root: Path, backup: Backup) -> None:
    wanted = backup.fingerprint.files
    current = read_files(root)
    changed = differences(wanted, current)

    # Deepest first, so a folder is empty by the time it's removed.
    for name in reversed(changed):
        if name in current and (name not in wanted or FOLDER in (wanted[name], current[name])):
            path = root / name
            path.rmdir() if current[name] == FOLDER else path.unlink()
    for name in changed:
        if name not in wanted:
            continue
        if wanted[name] == FOLDER:
            (root / name).mkdir()
        else:
            shutil.copy2(backup.files / name, root / name)


def summary(names: list[str], limit: int = 5) -> str:
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return ", ".join(names[:limit]) + more
