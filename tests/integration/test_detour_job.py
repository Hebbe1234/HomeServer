import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.commute import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app, default_registry
from homeserver.sources.base import Record, run_source
from homeserver.sources.detour.source import DetourSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

HOME = "57.0488,9.9217"
WORK = "57.1234,10.0456"
NOW = datetime(2026, 11, 24, 14, 0, tzinfo=UTC)  # Tuesday 15:00 Copenhagen
DIRECT = json.loads(Path("tests/fixtures/commute/route.json").read_text())
VIA = json.loads(Path("tests/fixtures/commute/route_waypoint.json").read_text())  # +180 s
ROUTE_URL = "https://api.tomtom.com/routing/1/calculateRoute/"


def _settings(database_url: str, threshold: int = 6) -> Settings:
    return Settings(
        database_url=database_url,
        home_lat=57.05,
        home_lon=9.92,
        tomtom_api_key=SecretStr("k"),
        commute_home=HOME,
        commute_work=WORK,
        detour_threshold_minutes=threshold,
    )


def _open_repo(session: Session):  # type: ignore[no-untyped-def]
    @contextmanager
    def open_repo():  # type: ignore[no-untyped-def]
        yield Repository(session)

    return open_repo


def _task(tid: str, content: str, labels: list[str] | None = None) -> dict[str, object]:
    return {
        "id": tid,
        "content": content,
        "priority": 1,
        "project_id": "p",
        "labels": ["errand"] if labels is None else labels,
    }


def seed(session: Session, tasks: list[dict[str, object]]) -> None:
    repo = Repository(session)
    repo.save_place("netto", "Netto", "ynab", 57.08, 9.98, NOW)
    repo.save_place("matas", "Matas", "ynab", 57.09, 9.99, NOW)
    repo.upsert_record(Record("todoist", "task_snapshot", "s", {"tasks": tasks}, NOW))
    session.flush()


def _source(
    database_url: str, session: Session, clock: FixedClock, threshold: int = 6
) -> DetourSource:
    return DetourSource(
        _settings(database_url, threshold), "k", HOME, WORK, _open_repo(session), clock, 30, 1440
    )


def _mock_tomtom() -> respx.Route:
    def respond(request: httpx.Request) -> httpx.Response:
        via = request.url.path.count(":") == 2
        return httpx.Response(200, json=VIA if via else DIRECT)

    return respx.get(url__startswith=ROUTE_URL).mock(side_effect=respond)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@respx.mock
async def test_job_fetches_once_per_place_per_day_and_stores_a_record(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    seed(session, [_task("1", "Buy milk at Netto"), _task("2", "Netto: bin bags")])
    route = _mock_tomtom()
    source = _source(database_url, session, clock)
    repo = Repository(session)

    assert await run_source(source, repo, clock)
    assert route.call_count == 2  # direct + via, once for the one place
    [record] = repo.list_records("detour", "detour")
    assert record.external_id == "2026-11-24|netto"
    assert record.payload["extra_seconds"] == 180

    clock.advance(timedelta(minutes=30))
    assert await run_source(source, repo, clock)
    assert route.call_count == 2  # cached for today
    assert len(repo.list_records("detour", "detour")) == 1


@respx.mock
@pytest.mark.parametrize(
    "when",
    [
        datetime(2026, 11, 24, 13, 59, tzinfo=UTC),  # 14:59, before the window
        datetime(2026, 11, 24, 16, 30, tzinfo=UTC),  # 17:30, window over
        datetime(2026, 11, 28, 14, 0, tzinfo=UTC),  # Saturday
        datetime(2026, 12, 25, 14, 0, tzinfo=UTC),  # Christmas Day
    ],
)
async def test_job_is_idle_outside_the_window_and_on_days_off(
    database_url: str, session: Session, when: datetime
) -> None:
    seed(session, [_task("1", "Buy milk at Netto")])
    route = _mock_tomtom()
    clock = FixedClock(when)

    assert await _source(database_url, session, clock).fetch() == []
    assert route.call_count == 0


@respx.mock
async def test_tomtom_error_stores_nothing_shows_nothing_and_retries(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    seed(session, [_task("1", "Buy milk at Netto")])
    route = respx.get(url__startswith=ROUTE_URL).respond(503)
    repo = Repository(session)

    assert await run_source(_source(database_url, session, clock), repo, clock)
    assert repo.list_records("detour", "detour") == []
    assert route.call_count == 1
    assert (await _get(_app(database_url, session, clock), "/detour")).json() == []


@respx.mock
async def test_only_labelled_errands_with_a_known_place_are_looked_up(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    seed(
        session,
        [
            _task("1", "Netto, no label", []),
            _task("2", "Something at Unknownshop"),
            _task("3", "Hidden Netto", ["errand", "gemt"]),
        ],
    )
    route = _mock_tomtom()

    assert await _source(database_url, session, clock).fetch() == []
    assert route.call_count == 0


def _app(database_url: str, session: Session, clock: FixedClock, threshold: int = 6) -> FastAPI:
    app = create_app(_settings(database_url, threshold), clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    app.state.open_repo = _open_repo(session)
    return app


async def _get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def _store(session: Session, norm: str, extra_seconds: int, at: datetime = NOW) -> None:
    day = at.date().isoformat()
    Repository(session).upsert_record(
        Record(
            "detour",
            "detour",
            f"{day}|{norm}",
            {"day": day, "place": norm, "extra_seconds": extra_seconds, "extra_metres": 900},
            at,
        )
    )
    session.flush()


@pytest.fixture
def apps() -> Iterator[list[FastAPI]]:
    made: list[FastAPI] = []
    yield made
    for app in made:
        app.state.engine.dispose()


async def test_api_shows_cheap_errands_grouped(
    database_url: str, session: Session, clock: FixedClock, apps: list[FastAPI]
) -> None:
    seed(session, [_task("1", "Milk at Netto"), _task("2", "Cream at Matas")])
    _store(session, "netto", 180)
    _store(session, "matas", 240)
    app = _app(database_url, session, clock)
    apps.append(app)

    body = (await _get(app, "/detour")).json()

    by_place = {d["place"]: d for d in body}
    assert set(by_place) == {"Netto", "Matas"}
    assert by_place["Netto"]["tasks"] == ["Milk at Netto"]
    assert by_place["Netto"]["extra_minutes"] == 3.0
    assert by_place["Matas"]["extra_minutes"] == 4.0
    # Netto and Matas are about 1.3 km apart: separate stops.
    assert by_place["Netto"]["stop"] == ["Netto"]


async def test_api_groups_places_within_150_metres(
    database_url: str, session: Session, clock: FixedClock, apps: list[FastAPI]
) -> None:
    repo = Repository(session)
    repo.save_place("netto", "Netto", "ynab", 57.0800, 9.9800, NOW)
    repo.save_place("matas", "Matas", "ynab", 57.0805, 9.9805, NOW)
    repo.upsert_record(
        Record(
            "todoist",
            "task_snapshot",
            "s",
            {"tasks": [_task("1", "Milk at Netto"), _task("2", "Cream at Matas")]},
            NOW,
        )
    )
    _store(session, "netto", 120)
    _store(session, "matas", 120)
    app = _app(database_url, session, clock)
    apps.append(app)

    body = (await _get(app, "/detour")).json()

    assert [sorted(d["stop"]) for d in body] == [["Matas", "Netto"]] * 2


async def test_api_hides_expensive_detours_and_yesterdays_records(
    database_url: str, session: Session, clock: FixedClock, apps: list[FastAPI]
) -> None:
    seed(session, [_task("1", "Milk at Netto"), _task("2", "Cream at Matas")])
    _store(session, "netto", 7 * 60)  # over the 6 minute threshold
    _store(session, "matas", 60, NOW - timedelta(days=1))  # not today's
    app = _app(database_url, session, clock)
    apps.append(app)

    assert (await _get(app, "/detour")).json() == []


async def test_api_empty_before_15_and_on_weekends(
    database_url: str, session: Session, apps: list[FastAPI]
) -> None:
    seed(session, [_task("1", "Milk at Netto")])
    for when in (
        datetime(2026, 11, 24, 12, 0, tzinfo=UTC),
        datetime(2026, 11, 28, 14, 0, tzinfo=UTC),
    ):
        _store(session, "netto", 60, when)
        app = _app(database_url, session, FixedClock(when))
        apps.append(app)
        assert (await _get(app, "/detour")).json() == []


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


async def test_mcp_get_commute_has_detours(
    database_url: str, session: Session, clock: FixedClock, apps: list[FastAPI]
) -> None:
    seed(session, [_task("1", "Milk at Netto")])
    _store(session, "netto", 180)
    Repository(session).upsert_record(
        Record(
            "commute",
            "drive_time",
            NOW.isoformat(),
            {
                "direction": "work_to_home",
                "travel_seconds": 1500,
                "no_traffic_seconds": 1400,
                "delay_seconds": 100,
            },
            NOW,
        )
    )
    session.flush()
    app = _app(database_url, session, clock)
    apps.append(app)

    async with _connect(app) as client:
        result = await client.call_tool("get_commute", {})

    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["detours"] == [
        {"place": "Netto", "tasks": ["Milk at Netto"], "extra_minutes": 3.0, "stop": ["Netto"]}
    ]


def test_registered_only_with_tomtom_and_both_ends(database_url: str, session: Session) -> None:
    names = {s.name for s in default_registry(_settings(database_url), _open_repo(session)).all()}
    assert "detour" in names
    bare = Settings(database_url=database_url, home_lat=57.05, home_lon=9.92)
    assert "detour" not in {s.name for s in default_registry(bare, _open_repo(session)).all()}
