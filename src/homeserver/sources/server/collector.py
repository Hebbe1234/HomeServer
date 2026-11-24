import contextlib
import shutil
from collections.abc import Callable, Iterable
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


def collect_metrics(
    disk_paths: Iterable[str],
    database_size: Callable[[], int | None],
    *,
    proc_dir: Path = PROC_DIR,
    disk_usage: Callable[[str], Any] = shutil.disk_usage,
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
    }
