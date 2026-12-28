import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_films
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


def film(session: Session, guid: str, title: str, watched: date, rating: float | None) -> None:
    at = datetime.combine(watched, time(12, 0), tzinfo=TZ).astimezone(UTC)
    Repository(session).upsert_record(
        Record(
            "letterboxd",
            "film_watch",
            guid,
            {
                "title": title,
                "year": 2020,
                "rating": rating,
                "rewatch": False,
                "tmdb_id": 1,
                "link": f"https://letterboxd.com/u/film/{guid}/",
                "review_text": None,
            },
            at,
        )
    )


def seed(session: Session) -> None:
    film(session, "a", "Alpha", date(2026, 11, 23), 4.0)
    film(session, "b", "Bravo", date(2026, 11, 2), None)
    film(session, "c", "Charlie", date(2026, 10, 20), 3.0)
    film(session, "d", "Delta", date(2026, 1, 5), 5.0)  # this year, outside the 90-day window
    film(session, "e", "Echo", date(2025, 12, 31), 1.0)  # last year
    Repository(session).mark_success("letterboxd", NOW - timedelta(hours=1))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def test_query_none_when_no_data(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_films(Repository(session), settings, clock, 90) is None


def test_query_orders_counts_and_averages(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_films(Repository(session), settings, clock, 90)

    assert result is not None
    assert [f.title for f in result.films] == ["Alpha", "Bravo", "Charlie"]
    assert result.films[0].watched == date(2026, 11, 23)
    assert result.films[1].rating is None
    assert result.average_rating == 3.5  # unrated ignored
    assert {m.month: m.count for m in result.monthly_counts} == {1: 1, 10: 1, 11: 2}
    assert result.year == 2026
    assert result.stale is False
    assert result.as_of == NOW - timedelta(hours=1)


def test_query_window_limits_films_but_not_counts(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_films(Repository(session), settings, clock, 10)

    assert result is not None
    assert [f.title for f in result.films] == ["Alpha"]
    assert result.average_rating == 4.0
    assert sum(m.count for m in result.monthly_counts) == 4


def test_query_average_none_when_nothing_rated(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    film(session, "x", "X", date(2026, 11, 20), None)
    session.flush()

    result = get_films(Repository(session), settings, clock, 90)

    assert result is not None
    assert result.average_rating is None


def test_query_stale(settings: Settings, session: Session) -> None:
    seed(session)

    result = get_films(Repository(session), settings, FixedClock(NOW + timedelta(days=3)), 90)

    assert result is not None
    assert result.stale is True


async def test_rest_404_when_empty(app: FastAPI) -> None:
    response = await get(app, "/films")

    assert response.status_code == 404
    assert response.json() == {"detail": "no film data yet"}


async def test_rest_returns_data(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/films?days=90")

    assert response.status_code == 200
    body = response.json()
    assert body["films"][0] == {
        "title": "Alpha",
        "year": 2020,
        "rating": 4.0,
        "rewatch": False,
        "watched": "2026-11-23",
        "link": "https://letterboxd.com/u/film/a/",
        "tmdb_id": 1,
    }
    assert body["average_rating"] == 3.5
    assert {"month": 11, "count": 2} in body["monthly_counts"]
    assert body["year"] == 2026


def seed_watchlist(session: Session) -> None:
    repo = Repository(session)
    for slug, title, days_ago in (("old", "Old Wish", 30), ("new", "New Wish", 1)):
        link = f"https://boxd.it/{slug}"
        payload = {"title": title, "year": 2001, "link": link}
        at = NOW - timedelta(days=days_ago)
        repo.upsert_record(Record("letterboxd", "film_watchlist", link, payload, at))
    repo.upsert_record(
        Record(
            "streaming",
            "film_streaming",
            "https://boxd.it/old",
            {
                "title": "Old Wish",
                "year": 2001,
                "tmdb_id": 7,
                "my_services": ["Netflix"],
                "genres": ["Drama"],
            },
            NOW,
        )
    )
    repo.upsert_record(Record("jellyfin", "film", "j1", {"title": "New Wish", "year": 2001}, NOW))
    repo.mark_success("streaming", NOW)
    session.flush()


def test_query_watchlist_newest_first_with_where_to_watch(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)
    seed_watchlist(session)

    result = get_films(Repository(session), settings, clock, 90)

    assert result is not None
    assert [(f.title, f.services, f.on_shelf, f.checked) for f in result.watchlist] == [
        ("New Wish", [], True, False),
        ("Old Wish", ["Netflix"], False, True),
    ]


def test_query_watchlist_drops_services_when_streaming_is_stale(
    settings: Settings, session: Session
) -> None:
    seed(session)
    seed_watchlist(session)

    later = FixedClock(NOW + timedelta(days=30))
    result = get_films(Repository(session), settings, later, 90)

    assert result is not None
    assert [f.services for f in result.watchlist] == [[], []]


async def test_rest_returns_watchlist(app: FastAPI, session: Session) -> None:
    seed(session)
    seed_watchlist(session)

    body = (await get(app, "/films")).json()

    assert body["watchlist"][1] == {
        "title": "Old Wish",
        "year": 2001,
        "link": "https://boxd.it/old",
        "services": ["Netflix"],
        "other_services": [],
        "checked": True,
        "on_shelf": False,
        "in_radarr": False,
        "tmdb_id": 7,
        "genres": ["Drama"],
        "watch": [
            {
                "service": "Netflix",
                "url": "https://www.netflix.com/search?q=Old%20Wish",
                "direct": False,
            }
        ],
    }
    assert body["can_add"] is False  # no Radarr configured


def test_query_watchlist_marks_films_already_in_radarr(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)
    seed_watchlist(session)
    payload = {"service": "radarr", "title": "Old Wish", "tmdb_id": 7}
    Repository(session).upsert_record(Record("arr", "inventory", "radarr:1", payload, NOW))
    session.flush()

    result = get_films(Repository(session), settings, clock, 90)

    assert result is not None
    assert [f.in_radarr for f in result.watchlist] == [False, True]


def with_radarr(app: FastAPI) -> None:
    app.state.settings = app.state.settings.model_copy(
        update={"radarr_url": "http://radarr.test", "radarr_api_key": SecretStr("k")}
    )


async def add(app: FastAPI, link: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post("/films/watchlist/add", json={"link": link})


@respx.mock(assert_all_called=False)
async def test_add_to_radarr_uses_the_usual_profile(
    respx_mock: respx.MockRouter, app: FastAPI, session: Session
) -> None:
    seed_watchlist(session)
    with_radarr(app)
    base = "http://radarr.test/api/v3"
    respx_mock.get(f"{base}/movie/lookup").respond(json=[{"tmdbId": 7, "title": "Old Wish"}])
    respx_mock.get(f"{base}/movie").respond(json=[{"qualityProfileId": 4}])
    respx_mock.get(f"{base}/rootfolder").respond(json=[{"path": "/data/movies"}])
    post = respx_mock.post(f"{base}/movie").respond(json={"id": 9})
    repo = Repository(session)
    repo.upsert_record(
        Record(
            "streaming",
            "film_streaming",
            "https://boxd.it/old",
            {"title": "Old Wish", "tmdb_id": 7, "my_services": []},
            NOW,
        )
    )
    session.flush()

    response = await add(app, "https://boxd.it/old")

    assert response.json() == {"status": "added"}
    sent = json.loads(post.calls.last.request.content)
    assert (sent["tmdbId"], sent["qualityProfileId"], sent["rootFolderPath"]) == (
        7,
        4,
        "/data/movies",
    )


@respx.mock(assert_all_called=False)
async def test_add_to_radarr_is_safe_to_repeat(
    respx_mock: respx.MockRouter, app: FastAPI, session: Session
) -> None:
    seed_watchlist(session)
    with_radarr(app)
    respx_mock.get("http://radarr.test/api/v3/movie/lookup").respond(
        json=[{"tmdbId": 7, "title": "New Wish", "year": 2001, "id": 3}]
    )

    response = await add(app, "https://boxd.it/new")

    assert response.json() == {"status": "already"}


@respx.mock(assert_all_called=False)
async def test_add_to_radarr_refuses_an_unsure_match(
    respx_mock: respx.MockRouter, app: FastAPI, session: Session
) -> None:
    seed_watchlist(session)
    with_radarr(app)
    respx_mock.get("http://radarr.test/api/v3/movie/lookup").respond(
        json=[{"tmdbId": 8, "title": "New Wish", "year": 1950}]
    )

    assert (await add(app, "https://boxd.it/new")).status_code == 422


async def test_add_to_radarr_only_takes_watchlist_films(app: FastAPI, session: Session) -> None:
    with_radarr(app)

    assert (await add(app, "https://boxd.it/nope")).status_code == 404


async def test_rest_rejects_bad_days(app: FastAPI) -> None:
    assert (await get(app, "/films?days=0")).status_code == 422
    assert (await get(app, "/films?days=4000")).status_code == 422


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
    rest = (await get(app, "/films?days=90")).json()

    async with connect(app) as client:
        result = await client.call_tool("list_films", {"days": 90})

    assert result.is_error is False
    # The diary tool leaves out the Films page's watchlist and Radarr button.
    assert result.structured_content == {
        k: v for k, v in rest.items() if k not in ("watchlist", "can_add")
    }


async def test_mcp_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("list_films", {})

    assert result.structured_content == {"available": False, "reason": "no film data yet"}


async def test_rest_watchlist_carries_tmdb_id_even_when_the_radar_is_old(
    app: FastAPI, session: Session
) -> None:
    seed(session)
    seed_watchlist(session)
    Repository(session).mark_success("streaming", NOW - timedelta(days=30))
    session.flush()

    body = (await get(app, "/films")).json()

    assert [(w["title"], w["tmdb_id"], w["checked"]) for w in body["watchlist"]] == [
        ("New Wish", None, False),
        ("Old Wish", 7, False),
    ]


def test_query_watchlist_links_films_that_jellyfin_has(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)
    seed_watchlist(session)
    repo = Repository(session)
    # "Old Wish" matches by TMDB id although Jellyfin names it otherwise, "New Wish" by title.
    by_id = {"title": "Gammelt ønske", "year": 2001, "tmdb_id": 7}
    repo.upsert_record(Record("jellyfin", "film", "jellyfin:abc", by_id, NOW))
    by_title = {"title": "New Wish", "year": 2001}
    repo.upsert_record(Record("jellyfin", "film", "jellyfin:def", by_title, NOW))
    session.flush()

    public = settings.model_copy(update={"public_host": "hub.example.com"})
    result = get_films(repo, public, clock, 90)

    assert result is not None
    base = "https://jellyfin.hub.example.com/web/#/details?id="
    assert [next((w.service, w.url) for w in f.watch) for f in result.watchlist] == [
        ("Jellyfin", base + "def"),
        ("Jellyfin", base + "abc"),
    ]
    # Without a public host there is no address to link to.
    unnamed = get_films(repo, settings, clock, 90)
    assert unnamed is not None
    assert [w.service for f in unnamed.watchlist for w in f.watch] == ["Netflix"]
