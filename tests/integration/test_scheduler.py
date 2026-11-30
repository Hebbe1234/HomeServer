import asyncio
from datetime import UTC, datetime

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.core.scheduler import build_scheduler
from homeserver.main import create_app
from homeserver.sources.base import Record, SourceRegistry, SourceStatus
from homeserver.store.db import make_open_repo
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


async def _wait_for_success(engine: Engine, name: str, max_wait_s: float = 10.0) -> SourceStatus:
    """Poll until the source's first run has committed a success (or fail after `max_wait_s`)."""
    deadline = asyncio.get_running_loop().time() + max_wait_s
    while asyncio.get_running_loop().time() < deadline:
        with Session(engine) as session:
            status = Repository(session).get_status(name)
        if status is not None and status.last_success is not None:
            return status
        await asyncio.sleep(0.05)
    raise AssertionError(f"source {name!r} did not complete a run within {max_wait_s}s")


def test_one_job_per_registered_source(engine: Engine) -> None:
    registry = SourceRegistry()
    registry.register(NamedSource("a", 5))
    registry.register(NamedSource("b", 10))

    scheduler = build_scheduler(registry, make_open_repo(engine), SystemLikeClock())

    assert sorted(job.id for job in scheduler.get_jobs()) == ["a", "b"]


async def test_lifespan_runs_each_source_once_at_startup(engine: Engine, database_url: str) -> None:
    source = NamedSource("startup-check", 60)
    registry = SourceRegistry()
    registry.register(source)
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, registry)

    async with app.router.lifespan_context(app):
        status = await _wait_for_success(engine, "startup-check")

    assert source.calls == 1
    assert status.last_success is not None


async def _noop() -> None:
    return None


def test_nightly_job_is_a_daily_cron_at_the_given_hour(engine: Engine) -> None:
    scheduler = build_scheduler(
        SourceRegistry(), make_open_repo(engine), SystemLikeClock(), [("nightly", _noop, 2)]
    )
    (job,) = scheduler.get_jobs()
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert job.id == "nightly" and fields["hour"] == "2" and fields["minute"] == "30"


async def test_after_success_hook_runs_only_for_successful_runs(engine: Engine) -> None:
    class Failing(NamedSource):
        async def fetch(self) -> list[Record]:
            raise RuntimeError("down")

    seen: list[str] = []

    async def hook(name: str) -> None:
        seen.append(name)

    from homeserver.core.scheduler import _run_job

    open_repo = make_open_repo(engine)
    await _run_job(NamedSource("ok-src", 5), open_repo, SystemLikeClock(), hook)
    await _run_job(Failing("bad-src", 5), open_repo, SystemLikeClock(), hook)
    assert seen == ["ok-src"]


def test_app_registers_nightly_search_reindex(engine: Engine, database_url: str) -> None:
    from homeserver.search.indexer import make_reindex_jobs

    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    nightly, after = make_reindex_jobs(settings, make_open_repo(engine))
    scheduler = build_scheduler(
        SourceRegistry(),
        make_open_repo(engine),
        SystemLikeClock(),
        [("search_reindex", nightly, 3)],
        after,
    )
    (job,) = scheduler.get_jobs()
    assert job.id == "search_reindex"


async def test_reindex_after_success_projects_only_that_source(
    engine: Engine, database_url: str
) -> None:
    from homeserver.search.indexer import make_reindex_jobs

    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    with Session(engine) as s:
        Repository(s).upsert_record(
            Record(
                "github",
                "dev_activity",
                "g",
                {"merged_24h": 2},
                datetime(2026, 11, 28, 12, tzinfo=UTC),
            )
        )
        s.commit()
    _, after = make_reindex_jobs(settings, make_open_repo(engine))
    await after("github")
    await after("nonexistent")  # no projection: ignored
    with Session(engine) as s:
        titles = [r[0] for r in s.execute(text("SELECT title FROM search_index"))]
    assert titles == ["2 PRs merged"]


def test_local_daily_job_runs_at_local_time(engine: Engine) -> None:
    async def job() -> None:
        pass

    scheduler = build_scheduler(
        SourceRegistry(),
        make_open_repo(engine),
        SystemLikeClock(),
        local_daily=[("spoken_brief", job, 6, 30)],
        timezone="Europe/Copenhagen",
    )
    (found,) = scheduler.get_jobs()
    assert found.id == "spoken_brief"
    fields = {f.name: str(f) for f in found.trigger.fields}
    assert fields["hour"] == "6"
    assert fields["minute"] == "30"
    assert str(found.trigger.timezone) == "Europe/Copenhagen"
