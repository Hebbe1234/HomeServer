from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.models import AgentShipEventRow, McpCallRow, SourceRunRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
SECRET_TITLE = "Divorce lawyer, 4500 kr"  # noqa: S105
SECRET_HASH = "deadbeef" * 8
SECRET_BODY = "balance 123456 kr at Nordea"  # noqa: S105


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def get(app: FastAPI, query: str = "") -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(f"/engine/events{query}")


def _seed(session: Session) -> None:
    t = NOW - timedelta(hours=1)
    session.add(SourceRunRow(source="todoist", started_at=t, ok=True, records=14))
    session.add(
        SourceRunRow(
            source="ynab",
            started_at=t - timedelta(minutes=5),
            ok=False,
            records=0,
            error=SECRET_TITLE,
        )
    )
    session.add(
        McpCallRow(
            at=t - timedelta(minutes=10),
            principal_kind="token",
            token_name="laptop",  # noqa: S106
            tool="get_today",
            sensitivity="private",
            sources=["todoist"],
            rows=3,
            bytes=900,
            duration_ms=800,
            args_hash=SECRET_HASH,
            ok=True,
        )
    )
    session.add(
        AgentShipEventRow(kind="merged_pr", number=9, occurred_at=t - timedelta(minutes=20))
    )
    repo = Repository(session)
    start = t - timedelta(minutes=30)
    repo.upsert_record(
        Record(
            "agent_runs",
            "agent_run",
            "autopilot|1",
            {
                "agent": "autopilot",
                "start": start.isoformat(),
                "end": (start + timedelta(minutes=9)).isoformat(),
                "exit_code": 0,
            },
            start,
        )
    )
    repo.upsert_record(
        Record(
            "agent_runs",
            "agent_skip",
            "janitor|2",
            {"agent": "janitor", "at": t.isoformat(), "level": "5h", "reason_class": "budget"},
            t - timedelta(minutes=40),
        )
    )
    repo.upsert_record(Record("todoist", "task", "x", {"title": SECRET_TITLE}, t))
    session.flush()


async def test_empty_tables(app: FastAPI) -> None:
    response = await get(app)
    assert response.status_code == 200
    assert response.json() == {"events": []}


async def test_feed_newest_first_and_private_fields_never_appear(
    app: FastAPI, session: Session
) -> None:
    _seed(session)
    response = await get(app)
    body = response.json()
    assert [e["kind"] for e in body["events"]] == [
        "source_run",
        "source_run",
        "mcp_call",
        "ship",
        "agent_run",
        "agent_skip",
    ]
    text = response.text
    for secret in (SECRET_TITLE, SECRET_HASH, SECRET_BODY, "Divorce", "args_hash"):
        assert secret not in text


async def test_cursor_gives_next_older_page(app: FastAPI, session: Session) -> None:
    _seed(session)
    first = (await get(app, "?limit=4")).json()["events"]
    second = (await get(app, f"?limit=4&before={first[-1]['id']}")).json()["events"]
    ids = [e["id"] for e in first + second]
    assert len(first) == 4 and len(second) == 2
    assert len(set(ids)) == 6


async def test_bad_cursor_is_422(app: FastAPI) -> None:
    assert (await get(app, "?before=nope")).status_code == 422


def test_auth_is_required(database_url: str) -> None:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        allowed_hosts="testserver",
        auth_enforce=True,
    )
    client = TestClient(create_app(settings))
    assert client.get("/engine/events").status_code == 401


async def _lamps(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/engine/lamps")


async def test_lamps_one_per_source_and_no_vitals(app: FastAPI, session: Session) -> None:
    names = [s.name for s in app.state.registry.all()]
    repo = Repository(session)
    repo.mark_error(names[0], NOW - timedelta(minutes=1), "boom")
    repo.mark_success(names[1], NOW - timedelta(days=30))
    session.flush()
    body = (await _lamps(app)).json()
    assert [x["name"] for x in body["sources"]] == names
    states = {x["name"]: x["state"] for x in body["sources"]}
    assert states[names[0]] == "failing"
    assert states[names[1]] == "stale"
    assert "idle" in states.values()
    assert body["vitals"] is None
    assert body["next_run"] is not None
    assert "boom" not in str(body)


async def test_lamps_vitals_from_server_metrics(app: FastAPI, session: Session) -> None:
    payload = {
        "disks": [{"path": "/", "total_bytes": 100, "used_bytes": 50, "free_bytes": 5_000_000_000}],
        "memory": {"total_bytes": 100, "available_bytes": 40},
        "load": {"load1": 0.5, "load5": 0.1, "load15": 0.1},
    }
    Repository(session).upsert_record(Record("server", "metrics", "x", payload, NOW))
    session.flush()
    body = (await _lamps(app)).json()
    assert body["vitals"] == {"disk_free_gb": 5.0, "mem_used_pct": 60.0, "load1": 0.5}


def test_lamps_need_auth(database_url: str) -> None:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        allowed_hosts="testserver",
        auth_enforce=True,
    )
    assert TestClient(create_app(settings)).get("/engine/lamps").status_code == 401
