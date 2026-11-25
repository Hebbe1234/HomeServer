from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_goal_progress
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 7, 2, 12, 0, tzinfo=UTC)  # halfway through 2026 (day 182 of 365)
CLOCK = FixedClock(NOW)
START, END = date(2026, 1, 1), date(2026, 12, 31)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def app(settings: Settings, session: Session) -> Iterator[FastAPI]:
    app = create_app(settings, clock=CLOCK)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def film(session: Session, guid: str, at: datetime) -> None:
    Repository(session).upsert_record(
        Record("letterboxd", "film_watch", guid, {"title": guid, "year": 2020}, at)
    )


def library(session: Session, at: datetime, loan_ids: list[str]) -> None:
    loans = [{"id": i, "title": i, "due": "2026-08-01"} for i in loan_ids]
    Repository(session).upsert_record(
        Record(
            "library",
            "library_snapshot",
            at.isoformat(),
            {"loans": loans, "reservations": []},
            at,
        )
    )


def goal(session: Session, metric: str, target: float = 100, name: str | None = None) -> int:
    g = Repository(session).add_goal(name or metric, metric, target, None, START, END, NOW)
    session.flush()
    return g.id


def test_empty_when_no_goals(settings: Settings, session: Session) -> None:
    assert get_goal_progress(Repository(session), settings, CLOCK) == []


def test_films_watched_counts_only_the_period(settings: Settings, session: Session) -> None:
    goal(session, "films_watched", 20)
    film(session, "in1", datetime(2026, 2, 1, 20, tzinfo=UTC))
    film(session, "in2", datetime(2026, 6, 1, 20, tzinfo=UTC))
    film(session, "last-year", datetime(2025, 12, 31, 20, tzinfo=UTC))
    film(session, "next-year", datetime(2027, 1, 1, 20, tzinfo=UTC))
    session.flush()

    (p,) = get_goal_progress(Repository(session), settings, CLOCK)

    assert p.progress == 2
    assert p.stale is False
    assert p.target == 20
    assert p.status == "behind"  # expected about 10
    assert p.unit == "films"


def test_library_loans_counts_distinct_loans(settings: Settings, session: Session) -> None:
    goal(session, "library_loans", 30)
    library(session, datetime(2026, 3, 1, 8, tzinfo=UTC), ["a", "b"])
    library(session, datetime(2026, 3, 2, 8, tzinfo=UTC), ["b", "c"])  # b seen again
    library(session, datetime(2025, 12, 1, 8, tzinfo=UTC), ["old"])
    session.flush()

    (p,) = get_goal_progress(Repository(session), settings, CLOCK)

    assert p.progress == 3
    assert p.unit == "books borrowed"
    assert p.stale is False


def test_manual_sums_entries(settings: Settings, session: Session) -> None:
    gid = goal(session, "manual", 10)
    repo = Repository(session)
    repo.add_goal_entry(gid, 2.5, date(2026, 3, 1), None)
    repo.add_goal_entry(gid, 3, date(2026, 4, 1), None)
    session.flush()

    (p,) = get_goal_progress(repo, settings, CLOCK)

    assert p.progress == 5.5
    assert p.fraction == 0.55
    assert p.stale is False
    assert p.status == "ahead"  # expected about 5


def test_no_data_is_zero_and_stale_not_an_error(settings: Settings, session: Session) -> None:
    goal(session, "films_watched")
    goal(session, "library_loans")
    session.flush()

    films, loans = get_goal_progress(Repository(session), settings, CLOCK)

    assert (films.progress, films.stale) == (0, True)
    assert (loans.progress, loans.stale) == (0, True)


def test_archived_goals_are_excluded(settings: Settings, session: Session) -> None:
    gid = goal(session, "manual")
    repo = Repository(session)
    repo.archive_goal(gid)
    session.flush()

    assert get_goal_progress(repo, settings, CLOCK) == []


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


@asynccontextmanager
async def connect(app: FastAPI) -> AsyncIterator[ClientSession]:
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    async with (
        http,
        app.state.mcp.session_manager.run(),
        streamable_http_client("http://localhost/mcp", http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


async def test_rest_and_mcp_return_the_same_list(app: FastAPI, session: Session) -> None:
    goal(session, "films_watched", 20)
    goal(session, "manual", 10, name="Run")
    film(session, "x", datetime(2026, 2, 1, 20, tzinfo=UTC))
    session.flush()

    response = await get(app, "/goals/progress")
    async with connect(app) as client:
        result = await client.call_tool("get_goal_progress", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}

    assert response.status_code == 200
    body = response.json()
    assert [g["name"] for g in body] == ["films_watched", "Run"]
    assert body[0]["progress"] == 1
    assert set(body[0]) >= {
        "id",
        "name",
        "metric",
        "unit",
        "period_start",
        "period_end",
        "target",
        "progress",
        "fraction",
        "expected_fraction",
        "projected_total",
        "days_left",
        "status",
        "stale",
    }
    assert result.is_error is False
    assert result.structured_content == {"result": body}
    annotations = tools["get_goal_progress"].annotations
    assert annotations is not None and annotations.read_only_hint is True


async def test_rest_empty_list(app: FastAPI) -> None:
    response = await get(app, "/goals/progress")

    assert response.status_code == 200
    assert response.json() == []


async def test_goals_badge_counts_only_behind_goals(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    behind = repo.add_goal("Behind", "manual", 10, "books", START, END, NOW)
    ahead = repo.add_goal("Ahead", "manual", 10, "books", START, END, NOW)
    repo.add_goal_entry(ahead.id, 9, date(2026, 6, 1), None)
    session.commit()
    assert behind.id != ahead.id

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        first = {b["id"]: b for b in (await client.get("/sources/badges")).json()}
        repo.add_goal_entry(behind.id, 9, date(2026, 6, 1), None)
        session.commit()
        second = {b["id"]: b for b in (await client.get("/sources/badges")).json()}

    assert first["goals"]["enabled"] is True
    assert first["goals"]["label"] == "Goals"
    assert first["goals"]["count"] == 1
    assert second["goals"]["count"] is None
