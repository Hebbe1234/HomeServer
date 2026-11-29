"""Nightly job that archives the pages behind Instapaper bookmarks (the backfill and new saves).

Bookmarks without an `archive_item` (or still `pending`) are fetched newest first, at most
`rate_per_minute` per minute and `run_cap` per run, so a first run backfills the whole library
over several nights and a normal night only picks up the new saves. Failed, blocked and gone
items are not retried by this job. A bookmark that has disappeared upstream while we hold a saved
copy is marked `gone` (the files stay): the archive rescued it.

Disk guard: the run stops cleanly (nothing half written) when free space is below
`min_free_bytes` or the archive directory has reached `max_archive_bytes`. The outcome of every
run is stored as one record (`instapaper` / `archive_run` / `last`) that server health and the
Grafana dashboard read.
"""

import asyncio
import logging
import os
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.sources.instapaper.archive import (
    BLOCKED,
    FAILED,
    GONE,
    PENDING,
    SAVED,
    ArchiveResult,
    archive_bookmark,
    new_client,
)
from homeserver.store.db import OpenRepo

log = logging.getLogger(__name__)

SOURCE = "instapaper"
KIND_RUN = "archive_run"
RUN_ID = "last"
STOP_DISK_LOW = "disk_low"
STOP_SIZE_CAP = "size_cap"
STOP_RUN_CAP = "run_cap"


@dataclass(frozen=True)
class Candidate:
    bookmark_id: int
    url: str | None
    gone: bool  # the bookmark has disappeared from Instapaper
    saved_at: datetime
    archive_status: str | None  # None: no archive_item yet


def dir_size(path: Path) -> int:
    """Total size of the files directly in `path`; 0 when it does not exist."""
    total = 0
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if entry.is_file():
                        total += entry.stat().st_size
                except OSError:
                    continue
    except OSError:
        return 0
    return total


async def run_archive_job(
    *,
    candidates: Callable[[], list[Candidate]],
    fetch: Callable[[int, str], Awaitable[ArchiveResult]],
    store: Callable[[int, str, ArchiveResult], None],
    rescue: Callable[[int, str | None], None],
    free_bytes: Callable[[], int],
    archive_bytes: Callable[[], int],
    sleep: Callable[[float], Awaitable[None]],
    now: Callable[[], datetime],
    rate_per_minute: int,
    run_cap: int,
    min_free_bytes: int,
    max_archive_bytes: int,
) -> dict[str, Any]:
    """One run; returns the summary that is also stored as the run record."""
    items = candidates()
    rescued = 0
    for c in items:
        if c.gone and c.archive_status == SAVED:
            rescue(c.bookmark_id, c.url)
            rescued += 1
    todo = sorted(
        (c for c in items if not c.gone and c.archive_status in (None, PENDING)),
        key=lambda c: c.saved_at,
        reverse=True,
    )
    counts = {SAVED: 0, BLOCKED: 0, FAILED: 0, GONE: 0}
    attempted = 0
    stopped: str | None = None
    for c in todo:
        if attempted >= run_cap:
            stopped = STOP_RUN_CAP
            break
        if free_bytes() < min_free_bytes:
            stopped = STOP_DISK_LOW
            break
        if archive_bytes() >= max_archive_bytes:
            stopped = STOP_SIZE_CAP
            break
        if attempted:
            await sleep(60.0 / rate_per_minute)
        attempted += 1
        if not c.url:
            result = ArchiveResult(FAILED, fetched_at=now(), error="bookmark has no url")
        else:
            result = await fetch(c.bookmark_id, c.url)
        store(c.bookmark_id, c.url or "", result)
        counts[result.status] = counts.get(result.status, 0) + 1
    return {
        "at": now().isoformat(),
        "attempted": attempted,
        "saved": counts[SAVED],
        "blocked": counts[BLOCKED],
        "failed": counts[FAILED],
        "gone": counts[GONE],
        "rescued": rescued,
        "remaining": len(todo) - attempted,
        "stopped": stopped,
        "free_bytes": free_bytes(),
        "archive_bytes": archive_bytes(),
    }


def make_archive_runner(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    """The scheduler job: wires the real database, fetcher and disk checks together."""
    archive_dir = Path(settings.archive_dir)

    def candidates() -> list[Candidate]:
        with open_repo() as repo:
            statuses = repo.list_archive_statuses()
            return [
                Candidate(
                    int(r.external_id),
                    r.payload.get("url"),
                    bool(r.payload.get("gone")),
                    datetime.fromisoformat(r.payload["saved_at"]),
                    statuses.get(int(r.external_id)),
                )
                for r in repo.list_records(SOURCE, "bookmark")
                if r.external_id.isdigit() and r.payload.get("saved_at")
            ]

    def store(bookmark_id: int, url: str, result: ArchiveResult) -> None:
        with open_repo() as repo:
            repo.upsert_archive_item(
                bookmark_id,
                url,
                result.status,
                result.path,
                result.bytes,
                result.fetched_at,
                result.error,
            )

    def rescue(bookmark_id: int, url: str | None) -> None:
        with open_repo() as repo:
            item = repo.get_archive_item(bookmark_id)
            if item is None:
                return
            repo.upsert_archive_item(
                bookmark_id,
                item.url,
                GONE,
                item.path,
                item.bytes,
                item.fetched_at,
                "bookmark gone upstream; local copy kept",
            )

    def free_bytes() -> int:
        probe = archive_dir
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        return shutil.disk_usage(probe).free

    async def run() -> None:
        async with new_client() as client:

            async def fetch(bookmark_id: int, url: str) -> ArchiveResult:
                return await archive_bookmark(client, bookmark_id, url, archive_dir, now=clock.now)

            summary = await run_archive_job(
                candidates=candidates,
                fetch=fetch,
                store=store,
                rescue=rescue,
                free_bytes=free_bytes,
                archive_bytes=lambda: dir_size(archive_dir),
                sleep=asyncio.sleep,
                now=clock.now,
                rate_per_minute=settings.archive_rate_per_minute,
                run_cap=settings.archive_run_cap,
                min_free_bytes=settings.archive_min_free_mb * 1_000_000,
                max_archive_bytes=settings.archive_max_mb * 1_000_000,
            )
        with open_repo() as repo:
            repo.upsert_record(Record(SOURCE, KIND_RUN, RUN_ID, summary, datetime.now(UTC)))
        log.info("archive run: %s", summary)

    async def guarded() -> None:
        try:
            await run()
        except Exception:
            log.exception("archive run failed")

    return guarded
