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
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
OUTAGE_START = NOW - timedelta(hours=5)


def _probe(target: str, at: datetime, latency: float | None) -> Record:
    return Record(
        "line",
        "probe",
        f"{target}@{at.isoformat()}",
        {"target": target, "ok": latency is not None, "latency_ms": latency, "at": at.isoformat()},
        at,
    )


def _seed(session: Session) -> None:
    repo = Repository(session)
    for i in range(300):  # five hours of minutes ending 5 minutes ago, with a 5-minute outage
        at = NOW - timedelta(minutes=300 - i)
        down = 100 <= i < 105
        repo.upsert_record(_probe("router", at, 1.0))
        repo.upsert_record(_probe("dns", at, None if down else 10.0))
        repo.upsert_record(_probe("https", at, None if down else 30.0))
    session.flush()


def _make_app(database_url: str, session: Session, enabled: bool = True) -> FastAPI:
    settings = Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, line_enabled=enabled
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    app.state.wish_log.record_in_background = app.state.wish_log.record
    return app


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = _make_app(database_url, session)
    yield app
    app.state.engine.dispose()


async def _get(app: FastAPI, path: str, params: dict[str, str] | None = None) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        return await client.get(path, params=params)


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


async def test_line_reports_outage_verdict_and_series(app: FastAPI, session: Session) -> None:
    _seed(session)
    body = (await _get(app, "/line")).json()
    assert body["status"] == "ok"
    assert len(body["outages"]) == 1
    outage = body["outages"][0]
    assert outage["kind"] == "isp" and outage["minutes"] == 5
    assert outage["targets"] == ["dns", "https"]
    assert "1 ISP outage" in body["verdict"]
    targets = {p["target"] for p in body["series"]}
    assert targets == {"router", "dns", "https"}
    assert all(datetime.fromisoformat(p["at"]) >= NOW - timedelta(hours=24) for p in body["series"])


async def test_mcp_tool_returns_the_same_data(app: FastAPI, session: Session) -> None:
    _seed(session)
    rest = (await _get(app, "/line")).json()
    async with _connect(app) as client:
        result = await client.call_tool("get_line_quality", {})
    assert result.is_error is False
    assert result.structured_content == rest


async def test_no_data_and_disabled_statuses(
    database_url: str, session: Session, app: FastAPI
) -> None:
    assert (await _get(app, "/line")).json()["status"] == "no_data"
    off = _make_app(database_url, session, enabled=False)
    try:
        _seed(session)
        assert (await _get(off, "/line")).json() == {
            "status": "disabled",
            "verdict": None,
            "outages": [],
            "congestion": [],
            "series": [],
        }
        assert (await _get(off, "/line/export")).status_code == 404
    finally:
        off.state.engine.dispose()


async def test_export_lists_outages_with_timestamps(app: FastAPI, session: Session) -> None:
    _seed(session)
    response = await _get(app, "/line/export", {"month": "2026-12"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    text = response.text
    assert text.startswith("# Internet line quality, December 2026")
    start = (OUTAGE_START + timedelta(minutes=100 - 0)).astimezone(UTC)
    local = (start + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")  # Copenhagen is UTC+1
    assert f"| {local} |" in text
    assert "ISP (router reachable)" in text


async def test_export_rejects_a_bad_month(app: FastAPI) -> None:
    assert (await _get(app, "/line/export", {"month": "2026-13"})).status_code == 422


async def test_export_lists_the_nightly_downloads(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    at = NOW - timedelta(days=1)
    payload = {"ok": True, "seconds": 3.2, "bytes": 8_000_000, "mbit_per_s": 20.0}
    repo.upsert_record(Record("line", "download", "2026-12-09", payload, at))
    session.flush()
    text = (await _get(app, "/line/export", {"month": "2026-12"})).text
    assert "## Nightly download test" in text and "20.0 Mbit/s (3.2 s)" in text
