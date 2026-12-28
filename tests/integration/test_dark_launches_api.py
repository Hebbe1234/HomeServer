from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.dark_launches import KIND, SOURCE
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


def _snap(name: str, day: str, **over: object) -> Record:
    payload: dict[str, object] = {
        "name": name,
        "registered": False,
        "missing": [f"{name}_token"],
        "parked": False,
        "owner_step": f"Set {name} token.",
        "issue": None,
        "first_dark": day,
        "dark_days": 0,
        "regressed": False,
    }
    payload.update(over)
    return Record(SOURCE, KIND, f"{name}|{day}", payload, NOW)


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    app.state.wish_log.record_in_background = app.state.wish_log.record
    yield app
    app.state.engine.dispose()


async def _get(app: FastAPI, path: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        return await client.get(path)


@asynccontextmanager
async def _connect(app: FastAPI) -> AsyncIterator[ClientSession]:
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    async with (
        http,
        app.state.mcp.session_manager.run(),
        streamable_http_client("http://localhost/mcp", http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


def _seed(session: Session) -> None:
    repo = Repository(session)
    old = (NOW - timedelta(days=1)).date().isoformat()
    today = NOW.date().isoformat()
    repo.upsert_record(_snap("garmin", old, dark_days=40))  # older snapshot: ignored
    repo.upsert_record(_snap("garmin", today, dark_days=41, issue=330))
    repo.upsert_record(_snap("storygraph", today, dark_days=3, regressed=True))
    repo.upsert_record(_snap("jellyfin", today, parked=True, dark_days=90))
    repo.upsert_record(_snap("todoist", today, registered=True, missing=[], dark_days=0))
    session.flush()


async def test_no_snapshot_gives_empty_list_and_message(app: FastAPI) -> None:
    resp = await _get(app, "/dark-launches")
    assert resp.status_code == 200
    assert resp.json() == {
        "entries": [],
        "parked": 0,
        "total": "No snapshot yet: the hub records one at start-up.",
    }


async def test_latest_snapshot_lists_dark_entries_and_counts_parked(
    app: FastAPI, session: Session
) -> None:
    _seed(session)
    body = (await _get(app, "/dark-launches")).json()
    assert [e["name"] for e in body["entries"]] == ["garmin", "storygraph"]
    garmin = body["entries"][0]
    assert garmin == {
        "name": "garmin",
        "missing": ["garmin_token"],
        "dark_days": 41,
        "regressed": False,
        "owner_step": "Set garmin token.",
        "issue": 330,
    }
    assert body["entries"][1]["regressed"] is True
    assert body["parked"] == 1
    assert body["total"] == "2 built but not running; longest dark 41 days"


async def test_nothing_dark_total(app: FastAPI, session: Session) -> None:
    Repository(session).upsert_record(
        _snap("todoist", NOW.date().isoformat(), registered=True, missing=[])
    )
    session.flush()
    body = (await _get(app, "/dark-launches")).json()
    assert body["entries"] == [] and body["total"] == "Nothing built is waiting to be switched on."


async def test_mcp_tool_returns_the_same_data(app: FastAPI, session: Session) -> None:
    _seed(session)
    rest = (await _get(app, "/dark-launches")).json()
    async with _connect(app) as client:
        result = await client.call_tool("get_dark_launches", {})
    assert result.is_error is False
    assert result.structured_content == rest
