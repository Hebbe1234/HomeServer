import logging
from collections.abc import Awaitable, Callable, Sequence
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from homeserver.core.clock import Clock
from homeserver.sources.base import Source, SourceRegistry, run_source
from homeserver.store.db import OpenRepo

logger = logging.getLogger(__name__)


async def _run_job(
    source: Source,
    open_repo: OpenRepo,
    clock: Clock,
    on_success: Callable[[str], Awaitable[None]] | None = None,
) -> None:
    with open_repo() as repo:
        ok = await run_source(source, repo, clock)
    if ok and on_success is not None:
        try:
            await on_success(source.name)
        except Exception:
            logger.exception("after-success hook failed for %s", source.name)


def build_scheduler(
    registry: SourceRegistry,
    open_repo: OpenRepo,
    clock: Clock,
    nightly: Sequence[tuple[str, Callable[[], Awaitable[None]], int]] = (),
    on_success: Callable[[str], Awaitable[None]] | None = None,
    local_daily: Sequence[tuple[str, Callable[[], Awaitable[None]], int, int]] = (),
    timezone: str = "UTC",
    every: Sequence[tuple[str, Callable[[], Awaitable[None]], int]] = (),
    weekly: Sequence[tuple[str, Callable[[], Awaitable[None]], int]] = (),
) -> AsyncIOScheduler:
    """One interval job per source; each also runs once as soon as the scheduler starts.

    `nightly` jobs are (id, coroutine function, UTC hour) and run once a day at that hour.
    `local_daily` jobs are (id, coroutine function, hour, minute) in `timezone` (DST aware).
    `every` jobs are (id, coroutine function, minutes) and run on a fixed interval.
    `weekly` jobs are (id, coroutine function, hour) and run on Mondays at that local hour.
    `on_success(source_name)` is awaited after a source run stored its records.
    """
    scheduler = AsyncIOScheduler(timezone="UTC")
    for source in registry.all():
        if getattr(source, "manual", False):  # fed by the user, nothing to fetch
            continue
        scheduler.add_job(
            _run_job,
            "interval",
            args=[source, open_repo, clock, on_success],
            minutes=source.interval_minutes,
            id=source.name,
            next_run_time=clock.now(),
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
        )
    for job_id, func, hour in nightly:
        scheduler.add_job(
            func,
            "cron",
            hour=hour,
            minute=30,
            id=job_id,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
    for job_id, func, hour, minute in local_daily:
        scheduler.add_job(
            func,
            "cron",
            hour=hour,
            minute=minute,
            timezone=ZoneInfo(timezone),
            id=job_id,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
    for job_id, func, minutes in every:
        scheduler.add_job(
            func,
            "interval",
            minutes=minutes,
            id=job_id,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
        )
    for job_id, func, hour in weekly:
        scheduler.add_job(
            func,
            "cron",
            day_of_week="mon",
            hour=hour,
            minute=15,
            timezone=ZoneInfo(timezone),
            id=job_id,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
    return scheduler
