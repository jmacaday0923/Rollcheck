"""Describes everything in a site, so two moments in its life can be compared."""

import hashlib
import os
import re
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path

from .shell import WP

# Kept out of backups, so the evidence of what went wrong survives an undo.
KEEP = {"wp-content/debug.log"}
FOLDER = "folder"


@dataclass(frozen=True)
class Fingerprint:
    files: dict[str, str]
    tables: dict[str, str]


def take_fingerprint(wp: WP) -> Fingerprint:
    return Fingerprint(files=read_files(wp.path), tables=read_tables(wp))


def differences(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))


def hash_file(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_files(root: Path) -> dict[str, str]:
    """Every file with its permissions and contents, and every folder."""
    found = {}
    for folder, folders, files in os.walk(root):
        for name in [*folders, *files]:
            path = Path(folder) / name
            relative = path.relative_to(root).as_posix()
            if relative in KEEP:
                continue
            if path.is_symlink():
                raise RuntimeError(f"{relative} is a symbolic link, which Rollcheck can't back up.")
            found[relative] = FOLDER if path.is_dir() else f"{path.stat().st_mode & 0o777:o} {hash_file(path)}"
    return found


def read_tables(wp: WP) -> dict[str, str]:
    """Every table's structure and contents, as MySQL itself reports them.

    This doesn't read the backup file, so a backup that lost something on the
    way out can't match just because it lost the same thing twice.
    """
    names = [name for name in query(wp, "SHOW TABLES;").split("\n") if name]
    if not names:
        return {}
    quoted = [f"`{name.replace('`', '``')}`" for name in names]
    checksums = query(wp, f"CHECKSUM TABLE {', '.join(quoted)};").split("\n")
    structures = query(wp, " ".join(f"SHOW CREATE TABLE {name};" for name in quoted)).split("\n")
    if not len(names) == len(checksums) == len(structures):
        raise RuntimeError("MySQL didn't describe every table.")
    return {
        name: f"rows {checksum.split(chr(9))[1]}\\n{plain_structure(structure.split(chr(9))[1])}"
        for name, checksum, structure in zip(names, checksums, structures)
    }


def plain_structure(sql: str) -> str:
    # MySQL 8 names a restored column's character set as well as its collation. The
    # collation already decides the character set, so the shorter form says the same.
    return re.sub(r" CHARACTER SET (\w+) COLLATE (?=\1_)", " COLLATE ", sql)


def first_difference(before: str, after: str) -> str:
    # MySQL prints line breaks inside a table's structure as a backslash and an n.
    pairs = zip_longest(before.split("\\n"), after.split("\\n"), fillvalue="nothing")
    return next((f"{old.strip()!r} became {new.strip()!r}" for old, new in pairs if old != new), "")


def query(wp: WP, sql: str) -> str:
    return wp("db", "query", "--skip-column-names", stdin=sql)
