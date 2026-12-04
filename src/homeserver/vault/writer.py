"""Plain-text life: write rendered days into VAULT_DIR (nightly job and backfill).

Files are `YYYY/MM/YYYY-MM-DD.md`. A write is atomic (temp file in the same folder, then rename)
and happens only when the content differs, so a second run changes nothing. Only complete days
(over in the home time zone) are written, and nothing is written below the free-space floor.
"""

import asyncio
import logging
import os
import shutil
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.db import OpenRepo
from homeserver.vault.render import VaultSections, collect_day, render_day

logger = logging.getLogger(__name__)

STOP_DISK_LOW = "disk_low"


@dataclass
class SyncResult:
    written: list[date] = field(default_factory=list)
    unchanged: int = 0
    existing: int = 0  # skipped on a resumed backfill
    empty: int = 0  # nothing to say about the day, no file
    incomplete: int = 0  # not over yet
    stopped: str | None = None


def day_path(root: Path, day: date) -> Path:
    return root / f"{day:%Y}" / f"{day:%m}" / f"{day.isoformat()}.md"


def _has(path: Path, data: bytes) -> bool:
    try:
        return path.read_bytes() == data
    except FileNotFoundError:
        return False


def write_if_changed(path: Path, text: str) -> bool:
    """Atomically write `text`; False (and no write at all) when the file already has it."""
    data = text.encode("utf-8")
    if _has(path, data):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def free_bytes(root: Path) -> int:
    probe = root
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def sync_days(
    root: Path,
    days: Iterable[date],
    render: Callable[[date], str | None],
    *,
    today: date,
    min_free_bytes: int,
    free: Callable[[], int],
    skip_existing: bool = False,
) -> SyncResult:
    """Write each complete day; stop at the first day that needs a write while disk is low."""
    result = SyncResult()
    for day in days:
        if day >= today:
            result.incomplete += 1
            continue
        path = day_path(root, day)
        if skip_existing and path.exists():
            result.existing += 1
            continue
        text = render(day)
        if text is None:
            result.empty += 1
            continue
        if _has(path, text.encode("utf-8")):
            result.unchanged += 1
            continue
        if free() < min_free_bytes:
            result.stopped = STOP_DISK_LOW
            logger.warning(
                "vault: stopped at %s, free space %d MB is below the %d MB floor",
                day,
                free() // 1_000_000,
                min_free_bytes // 1_000_000,
            )
            return result
        write_if_changed(path, text)
        result.written.append(day)
    return result


def sections_from(settings: Settings) -> VaultSections:
    return VaultSections(mood=settings.vault_include_mood)


def run_days(
    settings: Settings,
    open_repo: OpenRepo,
    clock: Clock,
    days: Iterable[date],
    *,
    skip_existing: bool = False,
) -> SyncResult:
    """Render and write `days` for the configured VAULT_DIR (which must be set)."""
    if not settings.vault_dir:
        raise ValueError("HOMESERVER_VAULT_DIR is not set")
    root = Path(settings.vault_dir)
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    sections = sections_from(settings)

    def render(day: date) -> str | None:
        with open_repo() as repo:
            # The brief is live (today only) and weekly titles are not stored per day, so a
            # past day carries neither.
            return render_day(collect_day(repo, settings, clock, day), sections)

    return sync_days(
        root,
        days,
        render,
        today=today,
        min_free_bytes=settings.vault_min_free_mb * 1_000_000,
        free=lambda: free_bytes(root),
        skip_existing=skip_existing,
    )


def backfill_days(today: date, count: int) -> list[date]:
    """The `count` complete days before `today`, oldest first."""
    return [today - timedelta(days=n) for n in range(count, 0, -1)]


def make_vault_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
        result = run_days(settings, open_repo, clock, [today - timedelta(days=1)])
        logger.info("vault nightly: %s", result)

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("vault nightly write failed")

    return job
