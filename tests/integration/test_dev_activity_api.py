from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.dev_activity import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_dev_activity
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def snap(
    session: Session,
    at: datetime,
    backlog: int,
    ideas: int,
    merged: int,
    total: int | None = None,
) -> None:
    payload: dict[str, int] = {"backlog": backlog, "ideas": ideas, "merged_24h": merged}
    if total is not None:  # older snapshots were stored before the running total existed
        payload["merged_total"] = total
    Repository(session).upsert_record(Record("github", "dev_activity", at.isoformat(), payload, at))


def seed(session: Session) -> None:
    snap(session, NOW - timedelta(days=2, hours=3), 30, 5, 1)
    snap(session, NOW - timedelta(days=2, hours=1), 31, 5, 2)  # last of its local day
    snap(session, NOW - timedelta(days=1), 28, 6, 4)
    snap(session, NOW - timedelta(hours=2), 25, 7, 3)
    snap(session, NOW - timedelta(minutes=10), 24, 7, 5)  # latest
    snap(session, NOW - timedelta(days=60), 99, 9, 9)  # outside the 30-day window
    Repository(session).mark_success("github", NOW - timedelta(minutes=10))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def test_query_empty_when_no_data(settings: Settings, session: Session, clock: FixedClock) -> None:
    result = get_dev_activity(Repository(session), settings, clock)

    assert result.backlog is None
    assert result.ideas is None
    assert result.merged_24h is None
    assert result.as_of is None
    assert result.stale is True
    assert result.history == []


def test_query_latest_and_one_point_per_day(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_dev_activity(Repository(session), settings, clock)

    assert (result.backlog, result.ideas, result.merged_24h) == (24, 7, 5)
    assert result.as_of == NOW - timedelta(minutes=10)
    assert result.stale is False
    days = [h.day.isoformat() for h in result.history]
    assert days == ["2026-11-22", "2026-11-23", "2026-11-24"]
    assert [(h.backlog, h.ideas, h.merged_24h) for h in result.history] == [
        (31, 5, 2),
        (28, 6, 4),
        (24, 7, 5),
    ]


def test_query_days_limits_history_only(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_dev_activity(Repository(session), settings, clock, days=1)

    assert [h.day.isoformat() for h in result.history] == ["2026-11-24"]
    assert result.backlog == 24


def test_query_stale(settings: Settings, session: Session) -> None:
    seed(session)

    result = get_dev_activity(Repository(session), settings, FixedClock(NOW + timedelta(days=1)))

    assert result.stale is True


async def test_rest_empty(app: FastAPI) -> None:
    response = await get(app, "/dev-activity")

    assert response.status_code == 200
    assert response.json() == {
        "backlog": None,
        "ideas": None,
        "merged_24h": None,
        "merged_total": None,
        "as_of": None,
        "stale": True,
        "history": [],
    }


async def test_rest_returns_data(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/dev-activity")

    assert response.status_code == 200
    body = response.json()
    assert (body["backlog"], body["ideas"], body["merged_24h"]) == (24, 7, 5)
    assert body["stale"] is False
    assert body["history"][0] == {
        "day": "2026-11-22",
        "backlog": 31,
        "ideas": 5,
        "merged_24h": 2,
        "merged_total": None,
    }
    assert len(body["history"]) == 3


async def test_rest_rejects_bad_days(app: FastAPI) -> None:
    assert (await get(app, "/dev-activity?days=0")).status_code == 422
    assert (await get(app, "/dev-activity?days=4000")).status_code == 422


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


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:
    seed(session)
    rest = (await get(app, "/dev-activity")).json()

    async with connect(app) as client:
        result = await client.call_tool("get_dev_activity", {})

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_matches_rest_when_empty(app: FastAPI) -> None:
    rest = (await get(app, "/dev-activity")).json()

    async with connect(app) as client:
        result = await client.call_tool("get_dev_activity", {})

    assert result.structured_content == rest


async def test_mcp_tool_is_read_only(app: FastAPI) -> None:
    async with connect(app) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}

    assert tools["get_dev_activity"].annotations is not None
    assert tools["get_dev_activity"].annotations.read_only_hint is True


def test_query_running_total_latest_and_per_day(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    snap(session, NOW - timedelta(days=2, hours=1), 31, 5, 2)  # no total stored yet
    snap(session, NOW - timedelta(days=1), 28, 6, 4, total=120)
    snap(session, NOW - timedelta(minutes=10), 24, 7, 5, total=125)
    Repository(session).mark_success("github", NOW - timedelta(minutes=10))
    session.flush()

    result = get_dev_activity(Repository(session), settings, clock)

    assert result.merged_total == 125
    assert [h.merged_total for h in result.history] == [None, 120, 125]


def test_query_running_total_none_for_old_snapshots_only(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_dev_activity(Repository(session), settings, clock)

    assert result.merged_total is None
