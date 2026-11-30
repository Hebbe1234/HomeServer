from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.film_night import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_film_night
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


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


def screening(session: Session, key: str, title: str, start: datetime, year: int | None) -> None:
    Repository(session).upsert_record(
        Record(
            "whats_on",
            "event",
            key,
            {
                "kind": "film",
                "title": title,
                "venue": "Biffen",
                "start": start.astimezone(TZ).isoformat(),
                "end": None,
                "url": f"https://v.example/{key}",
                "provider": "biffen",
                "extra": {"year": year} if year else {},
            },
            NOW,
        )
    )


def watchlist(session: Session, title: str, year: int | None) -> None:
    Repository(session).upsert_record(
        Record(
            "letterboxd",
            "film_watchlist",
            f"watchlist:{title.lower()}",
            {"title": title, "year": year, "link": ""},
            NOW,
        )
    )


def shelf(session: Session, item: str, title: str, year: int | None, played: bool = False) -> None:
    Repository(session).upsert_record(
        Record(
            "jellyfin",
            "film",
            f"jellyfin:{item}",
            {"title": title, "year": year, "played": played, "last_played": None},
            NOW,
        )
    )


def diary(session: Session, title: str, year: int) -> None:
    Repository(session).upsert_record(
        Record("letterboxd", "film_watch", f"d-{title}", {"title": title, "year": year}, NOW)
    )


def seed(session: Session) -> None:
    thursday = NOW + timedelta(days=1, hours=7)
    screening(session, "s1", "Anatomy of a Fall", thursday, 2023)
    screening(session, "s2", "Not Wanted", thursday, 2024)  # not on the watchlist
    screening(session, "s3", "Far Away", NOW + timedelta(days=10), 2024)  # outside 7 days
    screening(session, "s4", "Old", NOW - timedelta(days=1), 2020)  # past
    watchlist(session, "Anatomy of a Fall", 2023)
    watchlist(session, "Perfect Days", 2023)
    watchlist(session, "Far Away", 2024)
    shelf(session, "m1", "Perfect Days", 2023)
    shelf(session, "m2", "Amélie", 2001)
    shelf(session, "m3", "Heat", 1995, played=True)
    shelf(session, "m4", "Dune", 2021)
    diary(session, "Dune", 2021)  # seen via the diary
    Repository(session).mark_success("whats_on", NOW - timedelta(hours=1))
    Repository(session).mark_success("jellyfin", NOW - timedelta(hours=1))
    session.flush()


def test_none_without_any_data(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_film_night(Repository(session), settings, clock) is None


def test_matches_and_orders(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)

    r = get_film_night(Repository(session), settings, clock)

    assert r is not None
    assert [(f.title, f.source) for f in r.cinema_on_watchlist] == [("Anatomy of a Fall", "cinema")]
    assert r.cinema_on_watchlist[0].venue == "Biffen"
    assert [f.title for f in r.shelf_on_watchlist] == ["Perfect Days"]
    assert r.shelf_on_watchlist[0].source == "shelf"
    # unseen first; watched (played or in the diary) films are left out
    assert [f.title for f in r.shelf_other] == ["Amélie"]
    assert r.stale is False


def test_seen_watchlist_film_sorts_last(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    watchlist(session, "Aaa", 2000)
    watchlist(session, "Zzz", 2000)
    shelf(session, "1", "Aaa", 2000, played=True)
    shelf(session, "2", "Zzz", 2000)
    session.flush()

    r = get_film_night(Repository(session), settings, clock)

    assert r is not None
    assert [(f.title, f.seen) for f in r.shelf_on_watchlist] == [("Zzz", False), ("Aaa", True)]


def test_diacritics_and_case_match(settings: Settings, session: Session, clock: FixedClock) -> None:
    screening(session, "s1", "AMÉLIE", NOW + timedelta(days=1), None)
    watchlist(session, "amelie", 2001)
    session.flush()

    r = get_film_night(Repository(session), settings, clock)

    assert r is not None
    assert [f.title for f in r.cinema_on_watchlist] == ["AMÉLIE"]
    assert r.shelf_other == []


def test_only_shelf_degrades_gracefully(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    shelf(session, "1", "Heat", 1995)
    session.flush()

    r = get_film_night(Repository(session), settings, clock)

    assert r is not None
    assert r.cinema_on_watchlist == [] and r.shelf_on_watchlist == []
    assert [f.title for f in r.shelf_other] == ["Heat"]


def test_stale_when_a_source_is_old(settings: Settings, session: Session) -> None:
    seed(session)

    r = get_film_night(Repository(session), settings, FixedClock(NOW + timedelta(days=3)))

    assert r is not None
    assert r.stale is True


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


async def test_rest_404_when_empty(app: FastAPI) -> None:
    assert (await get(app, "/film-night")).status_code == 404


async def test_rest_returns_lists_and_stale_flag(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/film-night")

    assert response.status_code == 200
    body = response.json()
    assert body["stale"] is False
    first = body["cinema_on_watchlist"][0]
    assert first["title"] == "Anatomy of a Fall" and first["source"] == "cinema"
    assert first["venue"] == "Biffen" and first["start"].startswith("2026-11-26T")
    assert body["shelf_on_watchlist"][0]["title"] == "Perfect Days"
    assert [f["title"] for f in body["shelf_other"]] == ["Amélie"]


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
    rest: dict[str, Any] = (await get(app, "/film-night")).json()

    async with connect(app) as client:
        result = await client.call_tool("get_film_night", {})

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_film_night", {})
    assert result.structured_content is not None
    assert result.structured_content["available"] is False
