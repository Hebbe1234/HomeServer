from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.whats_on import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_whats_on
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

TZ = ZoneInfo("Europe/Copenhagen")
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


def event(
    session: Session,
    key: str,
    title: str,
    start: datetime,
    kind: str = "concert",
    venue: str = "Skraaen",
    **extra: Any,
) -> None:
    Repository(session).upsert_record(
        Record(
            "whats_on",
            "event",
            key,
            {
                "kind": kind,
                "title": title,
                "venue": venue,
                "start": start.astimezone(TZ).isoformat(),
                "end": None,
                "url": f"https://v.example/{key}",
                "provider": "p",
                "language": None,
                "three_d": None,
                "price": 100.0,
                "extra": extra,
            },
            NOW,
        )
    )


def diary(session: Session, guid: str, title: str, year: int) -> None:
    Repository(session).upsert_record(
        Record("letterboxd", "film_watch", guid, {"title": title, "year": year}, NOW)
    )


def seed(session: Session) -> None:
    event(session, "past", "Past Band", NOW - timedelta(days=1))
    event(session, "c1", "Soon Band", NOW + timedelta(days=1, hours=8))
    event(session, "c2", "Later Band", NOW + timedelta(days=3))
    event(session, "t1", "A Play", NOW + timedelta(days=1, hours=2), "theatre", "Teatret")
    event(session, "f1", "Amélie", NOW + timedelta(days=1), "film", "Kino", year=2001)
    event(session, "f2", "Dune", NOW + timedelta(days=2), "film", "Kino", year=2021)
    event(session, "f3", "Heat", NOW + timedelta(days=2), "film", "Kino")
    diary(session, "d1", "amelie", 2001)
    diary(session, "d2", "Dune", 1984)  # other year: a remake is not seen
    diary(session, "d3", "Heat", 1995)
    diary(session, "d4", "Heat", 2024)  # ambiguous without a year
    Repository(session).mark_success("whats_on", NOW - timedelta(hours=1))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def titles(result: Any) -> list[str]:
    return [e.title for e in result.events]


def test_query_none_when_no_events(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_whats_on(Repository(session), settings, clock) is None


def test_past_excluded_by_default_and_included_on_request(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)
    repo = Repository(session)

    default = get_whats_on(repo, settings, clock)
    assert default is not None
    assert "Past Band" not in titles(default)
    assert titles(default)[0] == "Amélie"  # soonest first
    assert default.stale is False
    assert default.as_of == NOW - timedelta(hours=1)

    everything = get_whats_on(repo, settings, clock, include_past=True)
    assert everything is not None
    assert titles(everything)[0] == "Past Band"


def test_filters_combine(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)
    repo = Repository(session)

    def run(**kw: Any) -> list[str]:
        result = get_whats_on(repo, settings, clock, **kw)
        assert result is not None
        return titles(result)

    assert run(kind="theatre") == ["A Play"]
    assert run(venue="kin") == ["Amélie", "Dune", "Heat"]
    assert run(kind="film", venue="KINO", day=date(2026, 11, 26)) == ["Dune", "Heat"]
    assert run(day=date(2026, 11, 25)) == ["Amélie", "A Play", "Soon Band"]
    assert run(kind="concert", day=date(2026, 11, 25)) == ["Soon Band"]
    assert run(kind="market") == []


def test_seen_only_on_matches_and_never_hides(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_whats_on(Repository(session), settings, clock)

    assert result is not None
    seen = {e.title: e.seen for e in result.events}
    assert seen["Amélie"] is True
    assert seen["Dune"] is False  # year mismatch
    assert seen["Heat"] is False  # ambiguous
    assert seen["Soon Band"] is False
    assert len(result.events) == 6


def test_stale(settings: Settings, session: Session) -> None:
    seed(session)

    result = get_whats_on(Repository(session), settings, FixedClock(NOW + timedelta(days=3)))

    assert result is not None
    assert result.stale is True


async def test_rest_404_when_empty(app: FastAPI) -> None:
    response = await get(app, "/whats-on")

    assert response.status_code == 404
    assert response.json() == {"detail": "no events yet"}


async def test_rest_returns_filtered_data(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/whats-on?kind=film&date=2026-11-25")

    assert response.status_code == 200
    body = response.json()
    assert [e["title"] for e in body["events"]] == ["Amélie"]
    assert body["events"][0] == {
        "kind": "film",
        "title": "Amélie",
        "venue": "Kino",
        "start": "2026-11-25T13:00:00+01:00",
        "end": None,
        "url": "https://v.example/f1",
        "provider": "p",
        "language": None,
        "three_d": None,
        "price": 100.0,
        "free": False,
        "seen": True,
    }
    assert body["stale"] is False


async def test_library_kind_and_free_flag(app: FastAPI, session: Session) -> None:
    event(
        session,
        "l1",
        "Strikkecafe",
        NOW + timedelta(days=1),
        "library",
        "Hovedbiblioteket",
        free=True,
    )
    event(session, "l2", "Foredrag", NOW + timedelta(days=2), "library", "Nibe", free=False)
    event(session, "c1", "Band", NOW + timedelta(days=1))
    Repository(session).mark_success("whats_on", NOW - timedelta(hours=1))

    body = (await get(app, "/whats-on?kind=library")).json()

    assert [(e["title"], e["free"]) for e in body["events"]] == [
        ("Strikkecafe", True),
        ("Foredrag", False),
    ]
    everything = (await get(app, "/whats-on")).json()
    assert {e["title"]: e["free"] for e in everything["events"]}["Band"] is False


async def test_rest_rejects_bad_kind_and_date(app: FastAPI) -> None:
    assert (await get(app, "/whats-on?kind=party")).status_code == 422
    assert (await get(app, "/whats-on?date=tomorrow")).status_code == 422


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
    rest = (await get(app, "/whats-on?kind=concert&venue=skraaen")).json()

    async with connect(app) as client:
        result = await client.call_tool("get_whats_on", {"kind": "concert", "venue": "skraaen"})

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_unavailable_when_empty_and_bad_input(app: FastAPI) -> None:
    async with connect(app) as client:
        empty = await client.call_tool("get_whats_on", {})
        bad = await client.call_tool("get_whats_on", {"kind": "party"})

    assert empty.structured_content == {"available": False, "reason": "no events yet"}
    assert bad.is_error is True
