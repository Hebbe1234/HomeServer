import asyncio
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from homeserver.core.config import Settings
from homeserver.core.scheduler import build_scheduler
from homeserver.main import create_app
from homeserver.sources.base import Record, SourceRegistry
from homeserver.store.repo import Repository


class SystemLikeClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class NamedSource:
    def __init__(self, name: str, interval_minutes: int) -> None:
        self.name = name
        self.interval_minutes = interval_minutes
        self.max_age_minutes = interval_minutes * 3
        self.calls = 0

    async def fetch(self) -> list[Record]:
        self.calls += 1
        return [Record(self.name, "current", "home", {"n": self.calls}, datetime.now(UTC))]


def test_one_job_per_registered_source(engine: Engine) -> None:
    registry = SourceRegistry()
    registry.register(NamedSource("a", 5))
    registry.register(NamedSource("b", 10))

    scheduler = build_scheduler(registry, sessionmaker(engine), SystemLikeClock())

    assert sorted(job.id for job in scheduler.get_jobs()) == ["a", "b"]


async def test_lifespan_runs_each_source_once_at_startup(engine: Engine, database_url: str) -> None:
    source = NamedSource("startup-check", 60)
    registry = SourceRegistry()
    registry.register(source)
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, registry)

    async with app.router.lifespan_context(app):
        for _ in range(50):
            if source.calls:
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.3)  # let the run commit

    assert source.calls == 1
    with Session(engine) as session:
        status = Repository(session).get_status("startup-check")
    assert status is not None
    assert status.last_success is not None
