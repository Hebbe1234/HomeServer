from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.edition import CLOSING_LINE
from homeserver.edition_job import build_snapshot
from homeserver.main import create_app
from homeserver.sources.base import Record, SourceRegistry
from homeserver.store.models import EditionSnapshotRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_mcp import connect

FRIDAY = datetime(2026, 12, 4, 5, 30, tzinfo=UTC)  # 06:30 in Copenhagen
SATURDAY = datetime(2026, 12, 5, 5, 30, tzinfo=UTC)


def _settings(url: str = "postgresql://u@h/db", enabled: bool = True) -> Settings:
    return Settings(database_url=url, home_lat=55.7, home_lon=12.5, edition_enabled=enabled)


def _headline(repo: Repository, outlet: str, title: str, at: datetime) -> None:
    repo.upsert_record(
        Record(
            "edition",
            "headline",
            f"{outlet}:{title}",
            {
                "outlet": outlet,
                "title": title,
                "link": f"https://x/{title}",
                "published": at.isoformat(),
            },
            at,
        )
    )


def _seed(repo: Repository, now: datetime) -> None:
    hour = timedelta(hours=1)
    _headline(repo, "DR", "Regeringen fremlægger ny finanslov", now - hour)
    _headline(repo, "Nordjyske", "Regeringen fremlægger ny finanslov i dag", now - 2 * hour)
    _headline(repo, "Nordjyske", "Ny bro over Limfjorden åbner", now - 3 * hour)


def test_builds_snapshot_with_clustered_stories(session: Session) -> None:
    repo = Repository(session)
    _seed(repo, FRIDAY)
    assert build_snapshot(repo, _settings(), FixedClock(FRIDAY)) is True
    row = session.scalars(select(EditionSnapshotRow)).one()
    assert row.local_date.isoformat() == "2026-12-04"
    assert row.payload["weekend"] is False
    assert row.payload["title"] == "The Edition"
    assert row.payload["closing"] == CLOSING_LINE
    first = row.payload["stories"][0]
    assert first["outlets"] == ["DR", "Nordjyske"]
    assert len(row.payload["stories"]) == 2


def test_second_run_same_day_keeps_the_first_snapshot(session: Session) -> None:
    repo = Repository(session)
    _seed(repo, FRIDAY)
    build_snapshot(repo, _settings(), FixedClock(FRIDAY))
    before = session.scalars(select(EditionSnapshotRow)).one().payload
    _headline(repo, "DR", "Helt ny nyhed om vejret", FRIDAY + timedelta(hours=3))
    assert build_snapshot(repo, _settings(), FixedClock(FRIDAY + timedelta(hours=4))) is False
    session.expire_all()
    assert session.scalars(select(EditionSnapshotRow)).one().payload == before


def test_next_local_day_gets_its_own_snapshot(session: Session) -> None:
    repo = Repository(session)
    _seed(repo, FRIDAY)
    build_snapshot(repo, _settings(), FixedClock(FRIDAY))
    assert build_snapshot(repo, _settings(), FixedClock(SATURDAY)) is True
    assert len(session.scalars(select(EditionSnapshotRow)).all()) == 2


def test_saturday_is_slow_saturday(session: Session) -> None:
    repo = Repository(session)
    _headline(repo, "DR", "Gammel historie om en fjord", SATURDAY - timedelta(days=4))
    _headline(repo, "DR", "Frisk nyhed i dag", SATURDAY - timedelta(hours=1))
    build_snapshot(repo, _settings(), FixedClock(SATURDAY))
    payload = session.scalars(select(EditionSnapshotRow)).one().payload
    assert payload["weekend"] is True
    assert payload["title"] == "Slow Saturday"
    assert payload["stories"] == []  # nothing both 3+ days old and still touched in 24 h


def test_no_records_still_snapshots_an_empty_paper(session: Session) -> None:
    build_snapshot(Repository(session), _settings(), FixedClock(FRIDAY))
    payload = session.scalars(select(EditionSnapshotRow)).one().payload
    assert payload["stories"] == []
    assert payload["closing"] == CLOSING_LINE


def _app(url: str, session: Session, now: datetime, enabled: bool = True) -> FastAPI:
    app = create_app(_settings(url, enabled), clock=FixedClock(now))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    return app


async def _get(app: FastAPI) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as c:
        return await c.get("/edition")


async def test_endpoint_empty_state_before_build(database_url: str, session: Session) -> None:
    app = _app(database_url, session, FRIDAY)
    resp = await _get(app)
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is False
    assert "06:30" in body["message"]
    app.state.engine.dispose()


async def test_endpoint_returns_snapshot_and_is_stable(database_url: str, session: Session) -> None:
    repo = Repository(session)
    _seed(repo, FRIDAY)
    build_snapshot(repo, _settings(), FixedClock(FRIDAY))
    app = _app(database_url, session, FRIDAY + timedelta(hours=6))
    first = (await _get(app)).json()
    _headline(repo, "DR", "Helt ny nyhed om vejret", FRIDAY + timedelta(hours=5))
    second = (await _get(app)).json()
    assert first == second
    assert first["available"] is True
    assert first["date"] == "2026-12-04"
    assert first["stories"][0]["headline"]
    assert set(first) == {
        "available",
        "built_at",
        "date",
        "title",
        "weekend",
        "closing",
        "stories",
    }
    app.state.engine.dispose()


async def test_endpoint_404_when_disabled(database_url: str, session: Session) -> None:
    app = _app(database_url, session, FRIDAY, enabled=False)
    assert (await _get(app)).status_code == 404
    app.state.engine.dispose()


@pytest.mark.parametrize("built", [False, True])
async def test_mcp_tool(database_url: str, session: Session, built: bool) -> None:
    repo = Repository(session)
    if built:
        _seed(repo, FRIDAY)
        build_snapshot(repo, _settings(), FixedClock(FRIDAY))
    app = _app(database_url, session, FRIDAY + timedelta(hours=1))
    async with connect(app) as client:
        result = await client.call_tool("get_edition", {})
    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["available"] is built
    if built:
        assert body["stories"]
    else:
        assert body["message"]
    app.state.engine.dispose()


async def test_app_starts_with_the_edition_enabled(database_url: str) -> None:
    """The morning fetch (source "edition") and the 06:30 build must not share a job id."""
    registry = SourceRegistry()
    registry.register(IdleEditionSource())
    settings = Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, edition_enabled=True
    )
    app = create_app(settings, registry)

    async with app.router.lifespan_context(app):
        pass


class IdleEditionSource:
    name = "edition"
    interval_minutes = 1440
    max_age_minutes = 2880

    async def fetch(self) -> list[Record]:
        return []
