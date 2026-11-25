from apscheduler.schedulers.asyncio import AsyncIOScheduler

from homeserver.core.clock import Clock
from homeserver.sources.base import Source, SourceRegistry, run_source
from homeserver.store.db import OpenRepo


async def _run_job(source: Source, open_repo: OpenRepo, clock: Clock) -> None:
    with open_repo() as repo:
        await run_source(source, repo, clock)


def build_scheduler(
    registry: SourceRegistry, open_repo: OpenRepo, clock: Clock
) -> AsyncIOScheduler:
    """One interval job per source; each also runs once as soon as the scheduler starts."""
    scheduler = AsyncIOScheduler(timezone="UTC")
    for source in registry.all():
        if getattr(source, "manual", False):  # fed by the user, nothing to fetch
            continue
        scheduler.add_job(
            _run_job,
            "interval",
            args=[source, open_repo, clock],
            minutes=source.interval_minutes,
            id=source.name,
            next_run_time=clock.now(),
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
        )
    return scheduler
