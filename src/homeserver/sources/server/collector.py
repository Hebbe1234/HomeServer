import contextlib
import shutil
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROC_DIR = Path("/proc")


def _read(path: Path) -> str | None:
    try:
        return path.read_text()
    except (OSError, UnicodeDecodeError):
        return None


def _meminfo(proc_dir: Path) -> dict[str, int | None]:
    values: dict[str, int | None] = {"total_bytes": None, "available_bytes": None}
    keys = {"MemTotal": "total_bytes", "MemAvailable": "available_bytes"}
    for line in (_read(proc_dir / "meminfo") or "").splitlines():
        name, _, rest = line.partition(":")
        parts = rest.split()
        if name in keys and parts:
            with contextlib.suppress(ValueError):
                values[keys[name]] = int(parts[0]) * 1024  # /proc reports kB
    return values


def _loadavg(proc_dir: Path) -> dict[str, float | None]:
    values: dict[str, float | None] = {"load1": None, "load5": None, "load15": None}
    parts = (_read(proc_dir / "loadavg") or "").split()
    if len(parts) >= 3:
        with contextlib.suppress(ValueError):
            values = dict(zip(values, (float(p) for p in parts[:3]), strict=True))
    return values


def _disk(path: str, disk_usage: Callable[[str], Any]) -> dict[str, Any]:
    try:
        usage = disk_usage(path)
        return {
            "path": path,
            "total_bytes": int(usage.total),
            "used_bytes": int(usage.used),
            "free_bytes": int(usage.free),
        }
    except (OSError, AttributeError, ValueError):
        return {"path": path, "total_bytes": None, "used_bytes": None, "free_bytes": None}


def newest_backup_age_minutes(backup_dir: str, *, now: datetime | None = None) -> float | None:
    """Age in minutes of the newest `homeserver-*.sql*` file (what deploy/backup.sh writes).

    None when the directory is missing, unreadable or holds no such file.
    """
    newest: float | None = None
    try:
        for path in Path(backup_dir).glob("homeserver-*.sql*"):
            with contextlib.suppress(OSError):
                if path.is_file():
                    mtime = path.stat().st_mtime
                    newest = mtime if newest is None else max(newest, mtime)
    except OSError:
        return None
    if newest is None:
        return None
    at = (now or datetime.now(UTC)).timestamp()
    return round(max(0.0, (at - newest) / 60), 1)


def collect_metrics(
    disk_paths: Iterable[str],
    database_size: Callable[[], int | None],
    *,
    proc_dir: Path = PROC_DIR,
    disk_usage: Callable[[str], Any] = shutil.disk_usage,
    backup_dir: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Host metrics as a JSON-safe dict. Anything unavailable (e.g. no /proc) is null."""
    try:
        db_bytes = database_size()
    except Exception:
        db_bytes = None
    return {
        "disks": [_disk(p, disk_usage) for p in disk_paths],
        "memory": _meminfo(proc_dir),
        "load": _loadavg(proc_dir),
        "database_size_bytes": db_bytes,
        "backup_age_minutes": (
            newest_backup_age_minutes(backup_dir, now=now) if backup_dir else None
        ),
    }
