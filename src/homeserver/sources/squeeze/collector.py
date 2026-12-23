import contextlib
from pathlib import Path
from typing import Any

PROC_DIR = Path("/proc")
PSI_FIELDS = ("some", "full")
PSI_WINDOWS = ("avg10", "avg300")


def _read(path: Path) -> str | None:
    try:
        return path.read_text()
    except (OSError, UnicodeDecodeError):
        return None


def _psi(proc_dir: Path, resource: str) -> dict[str, float | None]:
    """`some`/`full` avg10 and avg300 of /proc/pressure/<resource>; null without PSI."""
    values: dict[str, float | None] = {
        f"{resource}_{kind}_{window}": None for kind in PSI_FIELDS for window in PSI_WINDOWS
    }
    for line in (_read(proc_dir / "pressure" / resource) or "").splitlines():
        kind, _, rest = line.partition(" ")
        if kind not in PSI_FIELDS:
            continue
        for item in rest.split():
            window, _, number = item.partition("=")
            if window in PSI_WINDOWS:
                with contextlib.suppress(ValueError):
                    values[f"{resource}_{kind}_{window}"] = float(number)
    return values


def _meminfo(proc_dir: Path) -> dict[str, int | None]:
    found: dict[str, int] = {}
    for line in (_read(proc_dir / "meminfo") or "").splitlines():
        name, _, rest = line.partition(":")
        parts = rest.split()
        if name in ("SwapTotal", "SwapFree", "MemAvailable") and parts:
            with contextlib.suppress(ValueError):
                found[name] = int(parts[0]) * 1024  # /proc reports kB
    total, free = found.get("SwapTotal"), found.get("SwapFree")
    return {
        "swap_total_bytes": total,
        "swap_free_bytes": free,
        "swap_used_bytes": None if total is None or free is None else max(0, total - free),
        "mem_available_bytes": found.get("MemAvailable"),
    }


def _rss_bytes(status: str | None) -> int:
    for line in (status or "").splitlines():
        if line.startswith("VmRSS:"):
            parts = line.partition(":")[2].split()
            with contextlib.suppress(ValueError, IndexError):
                return int(parts[0]) * 1024
    return 0


def _claude_processes(proc_dir: Path) -> dict[str, int]:
    count = rss = 0
    try:
        entries = list(proc_dir.iterdir())
    except OSError:
        entries = []
    for entry in entries:
        if not entry.name.isdigit():
            continue
        comm = _read(entry / "comm")
        if comm is None or comm.strip() != "claude":
            continue
        count += 1
        rss += _rss_bytes(_read(entry / "status"))
    return {"claude_processes": count, "claude_rss_bytes": rss}


def collect_pressure(*, proc_dir: Path = PROC_DIR) -> dict[str, Any]:
    """Memory/IO pressure, swap and running agent processes as a JSON-safe dict.

    Anything unavailable (no PSI in the kernel, unreadable pid) is null or skipped, never an error.
    """
    return {
        **_psi(proc_dir, "memory"),
        **_psi(proc_dir, "io"),
        **_meminfo(proc_dir),
        **_claude_processes(proc_dir),
    }
