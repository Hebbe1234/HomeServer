from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime

import httpx
import pytest
import respx
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 4, 27, 8, 0, tzinfo=UTC)  # Monday; Ascension Thursday is 14 May


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def _offline() -> respx.MockRouter:
    """Nager.Date is down, so the Easter rules answer."""
    router = respx.mock(assert_all_called=False)
    router.get(url__regex=r"https://date\.nager\.at/.*").mock(return_value=httpx.Response(503))
    return router


async def get(app: FastAPI) -> dict[str, object]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/calendar/bridge-days")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def _event(session: Session, start: str, end: str, all_day: bool = True) -> None:
    ev = {"id": "e1", "summary": "Trip", "start": start, "end": end, "all_day": all_day}
    Repository(session).upsert_record(Record("gcal", "event_snapshot", "s", {"events": [ev]}, NOW))


async def test_lists_free_bridge_days_with_the_day_line(app: FastAPI) -> None:
    with _offline():
        body = await get(app)

    days = body["days"]
    assert isinstance(days, list)
    assert days[0] == {
        "date": "2026-05-15",
        "days_off": 4,
        "block_start": "2026-05-14",
        "block_end": "2026-05-17",
        "text": "Fri 15 May is a bridge day: take it off and get 4 days",
        "calendar_checked": False,
    }
    assert body["line"] == "Fri 15 May is a bridge day: take it off and get 4 days"


async def test_a_calendar_event_removes_the_bridge_day(app: FastAPI, session: Session) -> None:
    _event(session, "2026-05-15", "2026-05-16")
    with _offline():
        body = await get(app)

    assert "2026-05-15" not in [d["date"] for d in body["days"]]  # type: ignore[attr-defined]
    assert body["line"] is None


async def test_line_is_hidden_when_nothing_is_within_eight_weeks(
    app: FastAPI, clock: FixedClock
) -> None:
    clock.advance(datetime(2026, 6, 1, 8, 0, tzinfo=UTC) - NOW)
    with _offline():
        body = await get(app)

    assert body["line"] is None
    assert body["days"]  # later bridge days still listed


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


async def test_mcp_tool_matches_rest(app: FastAPI) -> None:
    with _offline():
        rest = await get(app)
        async with connect(app) as client:
            result = await client.call_tool("get_bridge_days", {})

    assert result.is_error is False
    assert result.structured_content == rest
