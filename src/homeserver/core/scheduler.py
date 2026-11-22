from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.orm import Session, sessionmaker

from homeserver.core.clock import Clock
from homeserver.sources.base import Source, SourceRegistry, run_source
from homeserver.store.repo import Repository


async def _run_job(source: Source, session_factory: "sessionmaker[Session]", clock: Clock) -> None:
    with session_factory() as session:
        await run_source(source, Repository(session), clock)


def build_scheduler(
    registry: SourceRegistry, session_factory: "sessionmaker[Session]", clock: Clock
) -> AsyncIOScheduler:
    """One interval job per source; each also runs once as soon as the scheduler starts."""
    scheduler = AsyncIOScheduler(timezone="UTC")
    for source in registry.all():
        scheduler.add_job(
            _run_job,
            "interval",
            args=[source, session_factory, clock],
            minutes=source.interval_minutes,
            id=source.name,
            next_run_time=clock.now(),
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
        )
    return scheduler
