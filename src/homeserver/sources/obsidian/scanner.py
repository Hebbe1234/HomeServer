"""Walk an Obsidian vault and return its shareable notes, sorted by path.

Only allow-listed folders are read, `.obsidian` and `.trash` and extra excludes are skipped,
private notes never leave this module, and nothing outside the root is followed.
"""

import logging
import os
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from homeserver.sources.obsidian.parser import Note, parse_note

logger = logging.getLogger(__name__)

ALWAYS_EXCLUDED = (".obsidian", ".trash", ".git")


def _clean_rel(value: str) -> str:
    """A normalised relative posix path; raises ValueError for absolute paths or `..`."""
    rel = PurePosixPath(value.strip().replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"path escapes the vault: {value!r}")
    return "/".join(p for p in rel.parts if p != ".")


def _excluded(rel: str, excludes: Iterable[str]) -> bool:
    parts = rel.split("/")
    return any(ex in parts or rel == ex or rel.startswith(ex + "/") for ex in excludes)


def _inside(root: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(root)
    except (ValueError, OSError):
        return False
    return True


def scan_vault(root: Path, folders: Iterable[str] = (), exclude: Iterable[str] = ()) -> list[Note]:
    """Notes of `folders` (empty means the whole vault) under `root`, private ones removed.

    Raises ValueError for a folder or exclude entry with `..` or an absolute path, and
    FileNotFoundError when the root is not a directory.
    """
    base = root.resolve()
    if not base.is_dir():
        raise FileNotFoundError(f"vault directory not found: {root}")
    starts = [_clean_rel(f) for f in folders if f.strip()] or [""]
    excludes = [*ALWAYS_EXCLUDED, *(_clean_rel(e) for e in exclude if e.strip())]

    seen: dict[str, Note] = {}
    for start in starts:
        top = base / start if start else base
        if not top.is_dir() or not _inside(base, top):
            logger.warning("obsidian folder skipped (missing or outside vault): %s", start)
            continue
        for dirpath, dirnames, filenames in os.walk(top, followlinks=False):
            here = Path(dirpath)
            rel_dir = here.relative_to(base).as_posix()
            dirnames[:] = sorted(
                d
                for d in dirnames
                if not _excluded(f"{rel_dir}/{d}".lstrip("./"), excludes)
                and _inside(base, here / d)
            )
            for name in sorted(filenames):
                if not name.lower().endswith(".md"):
                    continue
                file = here / name
                rel = file.relative_to(base).as_posix()
                if _excluded(rel, excludes) or not _inside(base, file) or not file.is_file():
                    continue
                if rel in seen:
                    continue
                try:
                    raw = file.read_bytes()
                    mtime = datetime.fromtimestamp(file.stat().st_mtime, UTC)
                except OSError:
                    logger.warning("obsidian note unreadable: %s", rel)
                    continue
                note = parse_note(rel, raw, mtime)
                if not note.private:
                    seen[rel] = note
    return [seen[p] for p in sorted(seen)]
