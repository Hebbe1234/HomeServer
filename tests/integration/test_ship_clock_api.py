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
from homeserver.store.models import ShipSampleRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)  # a Wednesday


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def seed(session: Session, days: int, per_day: int = 4, queue: int = 14) -> None:
    for i in range(days):
        session.add(
            ShipSampleRow(
                sample_date=(NOW - timedelta(days=i)).date(),
                closed_agent=per_day,
                closed_human=0,
                median_merge_hours=2.0,
                median_start_hours=1.0,
                queue_length=queue,
                stalled_human=1,
                avg_children=4.0,
                sampled_at=NOW,
            )
        )
    session.flush()


async def get(app: FastAPI, path: str = "/ship-clock") -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        return await c.get(path)


async def test_without_history_it_is_not_enough_data(app: FastAPI) -> None:
    body = (await get(app)).json()
    assert body["status"] == "not_enough_data"
    assert body["message"] == "Not enough data"
    assert body["amber"] is False


async def test_fourteen_queued_at_four_per_day(app: FastAPI, session: Session) -> None:
    seed(session, 10)
    body = (await get(app)).json()
    assert body["status"] == "ok"
    assert body["queue"] == 14 and body["throughput_per_day"] == 4.0
    assert body["days_high"] == 4 and body["finish_to"] == "2026-12-13"
    assert body["stalled_human"] == 1
    assert body["amber"] is False


async def test_slow_throughput_turns_amber(app: FastAPI, session: Session) -> None:
    seed(session, 10, per_day=1)
    assert (await get(app)).json()["amber"] is True


async def test_weekly_review_has_ship_line(app: FastAPI, session: Session) -> None:
    seed(session, 10)
    line = (await get(app, "/weekly-review")).json()["ship_line"]
    assert line is not None and "14 issues queued" in line


async def test_weekly_review_ship_line_null_without_history(app: FastAPI) -> None:
    assert (await get(app, "/weekly-review")).json()["ship_line"] is None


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
    seed(session, 10)
    rest = (await get(app)).json()
    async with connect(app) as client:
        result = await client.call_tool("get_ship_clock", {})
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert result.is_error is False
    assert result.structured_content == rest
    assert tools["get_ship_clock"].annotations is not None
    assert tools["get_ship_clock"].annotations.read_only_hint is True


async def test_what_if_shows_before_and_after(app: FastAPI, session: Session) -> None:
    seed(session, 10)
    body = (await get(app, "/ship-clock/what-if?ideas=2")).json()
    assert body["ideas"] == 2
    assert body["before"]["queue"] == 14
    assert body["after"]["queue"] == 22
    assert body["after"]["finish_to"] == "2026-12-15"
    # the stored clock is unchanged
    assert (await get(app)).json()["queue"] == 14


async def test_what_if_rejects_bad_counts(app: FastAPI) -> None:
    assert (await get(app, "/ship-clock/what-if?ideas=-1")).status_code == 422
    assert (await get(app, "/ship-clock/what-if?ideas=999")).status_code == 422
