"""Parse the backup size log that deploy/backup.sh appends to after every dump.

One line per backup: `<UTC time> dump_bytes=N seconds=N [archive_bytes=N]`. Only sizes and
durations are kept. Unreadable lines are skipped; a missing file is not an error.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

LOG_NAME = "backup-sizes.log"


@dataclass(frozen=True, slots=True)
class BackupSample:
    at: datetime  # UTC
    dump_bytes: int
    seconds: int
    archive_bytes: int | None


def parse_line(line: str) -> BackupSample | None:
    parts = line.split()
    if len(parts) < 3:
        return None
    try:
        at = datetime.fromisoformat(parts[0].replace("Z", "+00:00"))
    except ValueError:
        return None
    at = at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)
    fields: dict[str, int] = {}
    for part in parts[1:]:
        key, sep, value = part.partition("=")
        if not sep or not value.isascii() or not value.isdigit():
            return None
        fields[key] = int(value)
    if "dump_bytes" not in fields or "seconds" not in fields:
        return None
    return BackupSample(at, fields["dump_bytes"], fields["seconds"], fields.get("archive_bytes"))


def parse_log(text: str) -> list[BackupSample]:
    samples = [s for s in (parse_line(line) for line in text.splitlines()) if s is not None]
    return sorted(samples, key=lambda s: s.at)


def read_backup_log(backup_dir: str | None) -> list[BackupSample]:
    """The samples in `<backup_dir>/backup-sizes.log`; none when unset, missing or unreadable."""
    if not backup_dir:
        return []
    try:
        text = (Path(backup_dir) / LOG_NAME).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return parse_log(text)
