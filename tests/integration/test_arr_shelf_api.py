from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.film_night import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_arr_shelf, get_film_night
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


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


def calendar(
    session: Session,
    key: str,
    title: str,
    *,
    state: str = "arrived",
    file_added: datetime | None = None,
    release: datetime | None = None,
    tmdb_id: int | None = None,
    year: int | None = None,
    subtitle: str = "",
) -> None:
    service = key.split(":")[0]
    Repository(session).upsert_record(
        Record(
            "arr",
            "calendar",
            key,
            {
                "service": service,
                "title": title,
                "subtitle": subtitle,
                "release": release.isoformat() if release else None,
                "state": state,
                "year": year,
                "tmdb_id": tmdb_id,
                "file_added": file_added.isoformat() if file_added else None,
            },
            release or NOW,
        )
    )


def queue(session: Session, service: str, n: int) -> None:
    Repository(session).upsert_record(
        Record(
            "arr",
            "queue",
            service,
            {"service": service, "items": [{"title": f"t{i}"} for i in range(n)]},
            NOW,
        )
    )


def metrics(session: Session, used: int, total: int = 100, path: str = "/data") -> None:
    Repository(session).upsert_record(
        Record(
            "server",
            "metrics",
            f"m-{NOW.isoformat()}",
            {"disks": [{"path": path, "used_bytes": used, "total_bytes": total}]},
            NOW,
        )
    )


def seed(session: Session) -> None:
    calendar(
        session, "sonarr:1", "Show A", subtitle="S01E04 Four", file_added=NOW - timedelta(hours=3)
    )
    calendar(session, "radarr:2", "Film One", file_added=NOW - timedelta(hours=20), year=2026)
    calendar(session, "radarr:3", "Old Film", file_added=NOW - timedelta(hours=30))
    calendar(
        session,
        "sonarr:4",
        "Show B",
        state="upcoming",
        release=NOW + timedelta(days=2),
        subtitle="S02E01 Back",
    )
    calendar(session, "radarr:5", "Far Film", state="upcoming", release=NOW + timedelta(days=20))
    queue(session, "sonarr", 2)
    queue(session, "radarr", 1)
    Repository(session).mark_success("arr", NOW - timedelta(minutes=10))
    session.flush()


def test_none_without_arr_data(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_arr_shelf(Repository(session), settings, clock) is None


def test_new_in_last_24_hours_only(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)

    r = get_arr_shelf(Repository(session), settings, clock)

    assert r is not None
    assert [(i.title, i.subtitle) for i in r.arrived] == [
        ("Show A", "S01E04 Four"),
        ("Film One", ""),
    ]
    assert [i.title for i in r.upcoming] == ["Show B"]
    assert r.downloading == 3
    assert r.stale is False
    assert r.disk is None


def test_nothing_new_gives_empty_arrived(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    calendar(session, "radarr:3", "Old Film", file_added=NOW - timedelta(hours=30))
    session.flush()

    r = get_arr_shelf(Repository(session), settings, clock)

    assert r is not None and r.arrived == []


def test_arrived_without_file_date_falls_back_to_release(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    calendar(session, "radarr:3", "Fresh", release=NOW - timedelta(hours=5))
    session.flush()

    r = get_arr_shelf(Repository(session), settings, clock)

    assert r is not None and [i.title for i in r.arrived] == ["Fresh"]


def test_disk_guard_fires_at_threshold(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)
    metrics(session, used=85)
    session.flush()

    r = get_arr_shelf(Repository(session), settings, clock)

    assert r is not None and r.disk is not None
    assert r.disk.path == "/data" and r.disk.percent == 85 and r.disk.threshold == 85


def test_disk_guard_quiet_below_threshold(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)
    metrics(session, used=84)
    session.flush()

    r = get_arr_shelf(Repository(session), settings, clock)

    assert r is not None and r.disk is None


def test_disk_guard_uses_setting_and_media_path(session: Session, database_url: str) -> None:
    custom = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        arr_disk_warn_percent=70,
        arr_media_path="/media",
    )
    seed(session)
    metrics(session, used=75, path="/media")
    session.flush()

    r = get_arr_shelf(Repository(session), custom, FixedClock(NOW))

    assert r is not None and r.disk is not None and r.disk.path == "/media"
    assert r.disk.threshold == 70


def shelf_film(session: Session, item: str, title: str, year: int, tmdb: int | None) -> None:
    Repository(session).upsert_record(
        Record(
            "jellyfin",
            "film",
            f"jellyfin:{item}",
            {"title": title, "year": year, "tmdb_id": tmdb, "played": False, "last_played": None},
            NOW,
        )
    )


def screening(session: Session, key: str, title: str, year: int, start: datetime) -> None:
    Repository(session).upsert_record(
        Record(
            "whats_on",
            "event",
            key,
            {
                "kind": "film",
                "title": title,
                "venue": "Biffen",
                "start": start.isoformat(),
                "end": None,
                "url": None,
                "provider": "biffen",
                "extra": {"year": year},
            },
            NOW,
        )
    )


def watchlist(session: Session, title: str, year: int) -> None:
    Repository(session).upsert_record(
        Record(
            "letterboxd",
            "film_watchlist",
            f"w:{title}",
            {"title": title, "year": year, "link": ""},
            NOW,
        )
    )


def test_film_night_ranks_shelf_film_above_equal_cinema_film(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    soon = NOW + timedelta(days=1)
    # Aaa is earlier and sorts first by title/time, but Zzz is on the shelf.
    screening(session, "s1", "Aaa", 2024, soon)
    screening(session, "s2", "Zzz", 2024, soon + timedelta(hours=2))
    watchlist(session, "Aaa", 2024)
    watchlist(session, "Zzz", 2024)
    shelf_film(session, "j1", "Zzz", 2024, 900)
    session.flush()

    r = get_film_night(Repository(session), settings, clock)

    assert r is not None
    assert [(f.title, f.on_shelf) for f in r.cinema_on_watchlist] == [
        ("Zzz", True),
        ("Aaa", False),
    ]


def test_film_night_shelf_includes_radarr_film_matched_by_tmdb(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    watchlist(session, "Radarr Only", 2025)
    watchlist(session, "Both", 2025)
    shelf_film(session, "j1", "Both", 2025, 77)
    calendar(session, "radarr:1", "Both (Retitled)", file_added=NOW, tmdb_id=77, year=2025)
    calendar(session, "radarr:2", "Radarr Only", file_added=NOW, tmdb_id=78, year=2025)
    calendar(session, "radarr:3", "Not Yet", state="upcoming", tmdb_id=79, year=2025)
    session.flush()

    r = get_film_night(Repository(session), settings, clock)

    assert r is not None
    # the tmdb match dedupes Jellyfin and Radarr; the file-less Radarr film is not on the shelf
    assert sorted(f.title for f in r.shelf_on_watchlist) == ["Both", "Radarr Only"]
    assert all(f.on_shelf for f in r.shelf_on_watchlist)


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


async def test_rest_404_when_empty(app: FastAPI) -> None:
    assert (await get(app, "/arr")).status_code == 404


async def test_rest_returns_shelf(app: FastAPI, session: Session) -> None:
    seed(session)
    metrics(session, used=90)
    session.flush()

    response = await get(app, "/arr")

    assert response.status_code == 200
    body = response.json()
    assert [a["title"] for a in body["arrived"]] == ["Show A", "Film One"]
    assert body["arrived"][0]["service"] == "sonarr"
    assert body["upcoming"][0]["title"] == "Show B"
    assert body["downloading"] == 3
    assert body["disk"]["percent"] == 90 and body["disk"]["threshold"] == 85
    assert body["stale"] is False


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
    rest: dict[str, Any] = (await get(app, "/arr")).json()

    async with connect(app) as client:
        result = await client.call_tool("get_arr_shelf", {})

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_arr_shelf", {})
    assert result.structured_content is not None
    assert result.structured_content["available"] is False
