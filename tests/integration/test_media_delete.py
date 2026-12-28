import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.media import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
JF, RADARR, SONARR = "http://jf.test", "http://radarr.test", "http://sonarr.test"
FILM, SHOW, STRAY = "a" * 32, "b" * 32, "c" * 32


def stored(item_id: str, kind: str, title: str, size: int) -> dict[str, object]:
    return {
        "id": item_id,
        "kind": kind,
        "title": title,
        "year": 2000,
        "size_bytes": size,
        "seasons": [],
    }


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(  # type: ignore[call-arg]
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        jellyfin_url=JF,
        jellyfin_api_key=SecretStr("jk"),
        radarr_url=RADARR,
        radarr_api_key=SecretStr("rk"),
        sonarr_url=SONARR,
        sonarr_api_key=SecretStr("sk"),
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    Repository(session).upsert_record(
        Record(
            "jellyfin",
            "storage",
            "jellyfin-storage",
            {
                "items": [
                    stored(FILM, "movie", "Film", 3000),
                    {
                        **stored(SHOW, "series", "Show", 2000),
                        "seasons": [
                            {"number": 1, "size_bytes": 1500, "episodes": 2},
                            {"number": 2, "size_bytes": 500, "episodes": 1},
                        ],
                    },
                    stored(STRAY, "movie", "Stray", 1000),
                ]
            },
            NOW - timedelta(hours=1),
        )
    )
    session.flush()
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, path: str, body: object = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, path, json=body)


def upstream(mock: respx.MockRouter) -> None:
    mock.get(f"{JF}/Users").respond(json=[{"Id": "u1"}])
    items = {
        FILM: {"Id": FILM, "Type": "Movie", "ProviderIds": {"Tmdb": "11"}},
        SHOW: {"Id": SHOW, "Type": "Series", "ProviderIds": {"Tvdb": "22"}},
        STRAY: {"Id": STRAY, "Type": "Movie", "ProviderIds": {"Tmdb": "99"}},
    }

    def jellyfin(request: httpx.Request) -> httpx.Response:
        wanted = request.url.params["Ids"].split(",")
        return httpx.Response(200, json={"Items": [items[i] for i in wanted]})

    mock.get(f"{JF}/Items").mock(side_effect=jellyfin)
    mock.get(f"{RADARR}/api/v3/movie").respond(json=[{"id": 1, "title": "x", "tmdbId": 11}])
    mock.get(f"{SONARR}/api/v3/series").respond(json=[{"id": 5, "title": "y", "tvdbId": 22}])


async def storage(app: FastAPI) -> dict[str, bool]:
    return {
        i["id"]: i["marked"] for i in (await call(app, "GET", "/media/storage")).json()["items"]
    }


async def test_mark_and_unmark(app: FastAPI) -> None:
    assert (await call(app, "PUT", f"/media/marks/{FILM}")).status_code == 204
    assert await storage(app) == {FILM: True, SHOW: False, STRAY: False}
    assert (await call(app, "DELETE", f"/media/marks/{FILM}")).status_code == 204
    assert await storage(app) == {FILM: False, SHOW: False, STRAY: False}


async def test_marking_an_unknown_title_is_404(app: FastAPI) -> None:
    assert (await call(app, "PUT", f"/media/marks/{'d' * 32}")).status_code == 404


async def test_delete_needs_confirm(app: FastAPI) -> None:
    await call(app, "PUT", f"/media/marks/{FILM}")
    body = {"items": [{"id": FILM}]}
    with respx.mock(assert_all_called=False) as mock:
        upstream(mock)
        assert (await call(app, "POST", "/media/marks/delete", body)).status_code == 400
        assert not mock.calls


async def test_delete_removes_only_listed_and_marked_titles(app: FastAPI) -> None:
    await call(app, "PUT", f"/media/marks/{FILM}")
    await call(app, "PUT", f"/media/marks/{SHOW}")
    with respx.mock(assert_all_called=False) as mock:
        upstream(mock)
        film = mock.delete(f"{RADARR}/api/v3/movie/1").respond(200)
        show = mock.delete(f"{SONARR}/api/v3/series/5").respond(200)
        # SHOW is marked but not listed; STRAY is listed but not marked.
        r = await call(
            app,
            "POST",
            "/media/marks/delete",
            {"items": [{"id": FILM}, {"id": STRAY}], "confirm": True},
        )
    assert r.json() == {
        "deleted": [{"id": FILM, "season": None}],
        "failed": [],
        "freed_bytes": 3000,
    }
    assert film.called and not show.called
    assert film.calls[0].request.url.params["deleteFiles"] == "true"
    assert await storage(app) == {SHOW: True, STRAY: False}


async def test_unmatched_and_failing_titles_stay_marked(app: FastAPI) -> None:
    await call(app, "PUT", f"/media/marks/{STRAY}")
    await call(app, "PUT", f"/media/marks/{SHOW}")
    with respx.mock(assert_all_called=False) as mock:
        upstream(mock)
        mock.delete(f"{SONARR}/api/v3/series/5").respond(500)
        r = await call(
            app,
            "POST",
            "/media/marks/delete",
            {"items": [{"id": STRAY}, {"id": SHOW}], "confirm": True},
        )
    assert r.json()["deleted"] == []
    assert {f["title"]: f["reason"] for f in r.json()["failed"]} == {
        "Stray": "not found in Radarr",
        "Show": "Sonarr could not delete it",
    }
    assert await storage(app) == {FILM: False, SHOW: True, STRAY: True}


async def test_delete_is_502_when_jellyfin_is_down(app: FastAPI) -> None:
    await call(app, "PUT", f"/media/marks/{FILM}")
    with respx.mock as mock:
        mock.get(f"{JF}/Users").respond(500)
        r = await call(
            app, "POST", "/media/marks/delete", {"items": [{"id": FILM}], "confirm": True}
        )
    assert r.status_code == 502


async def seasons(app: FastAPI) -> dict[int, bool]:
    items = (await call(app, "GET", "/media/storage")).json()["items"]
    show = next(i for i in items if i["id"] == SHOW)
    return {s["number"]: s["marked"] for s in show["seasons"]}


async def test_mark_a_season(app: FastAPI) -> None:
    assert (await call(app, "PUT", f"/media/marks/{SHOW}?season=2")).status_code == 204
    assert await seasons(app) == {1: False, 2: True}
    assert (await storage(app))[SHOW] is False
    assert (await call(app, "PUT", f"/media/marks/{SHOW}?season=7")).status_code == 404
    assert (await call(app, "PUT", f"/media/marks/{FILM}?season=1")).status_code == 404
    assert (await call(app, "DELETE", f"/media/marks/{SHOW}?season=2")).status_code == 204
    assert await seasons(app) == {1: False, 2: False}


def sonarr_season(mock: respx.MockRouter) -> dict[str, respx.Route]:
    mock.get(f"{SONARR}/api/v3/series/5").respond(
        json={
            "id": 5,
            "title": "y",
            "seasons": [
                {"seasonNumber": 1, "monitored": True},
                {"seasonNumber": 2, "monitored": True},
            ],
        }
    )
    mock.get(f"{SONARR}/api/v3/episode").respond(
        json=[{"id": 70, "seasonNumber": 2}, {"id": 60, "seasonNumber": 1}]
    )
    mock.get(f"{SONARR}/api/v3/episodefile").respond(
        json=[{"id": 700, "seasonNumber": 2}, {"id": 600, "seasonNumber": 1}]
    )
    return {
        "series": mock.put(f"{SONARR}/api/v3/series/5").respond(202, json={}),
        "episodes": mock.put(f"{SONARR}/api/v3/episode/monitor").respond(202, json=[]),
        "files": mock.delete(f"{SONARR}/api/v3/episodefile/bulk").respond(200, json={}),
    }


async def test_delete_a_season_unmonitors_it_and_deletes_only_its_files(app: FastAPI) -> None:
    await call(app, "PUT", f"/media/marks/{SHOW}?season=2")
    with respx.mock(assert_all_called=False) as mock:
        upstream(mock)
        routes = sonarr_season(mock)
        body = {"items": [{"id": SHOW, "season": 2}], "confirm": True}
        r = await call(app, "POST", "/media/marks/delete", body)
        order = [c.request.method + " " + c.request.url.path for c in mock.calls]
    assert r.json() == {"deleted": [{"id": SHOW, "season": 2}], "failed": [], "freed_bytes": 500}
    series = json.loads(routes["series"].calls[0].request.content)
    assert [s["monitored"] for s in series["seasons"]] == [True, False]
    assert json.loads(routes["episodes"].calls[0].request.content) == {
        "episodeIds": [70],
        "monitored": False,
    }
    assert json.loads(routes["files"].calls[0].request.content) == {"episodeFileIds": [700]}
    assert order.index("PUT /api/v3/series/5") < order.index("DELETE /api/v3/episodefile/bulk")
    assert await seasons(app) == {1: False}
    items = (await call(app, "GET", "/media/storage")).json()["items"]
    assert next(i for i in items if i["id"] == SHOW)["size_bytes"] == 1500


async def test_a_season_is_not_deleted_when_sonarr_cannot_unmonitor_it(app: FastAPI) -> None:
    await call(app, "PUT", f"/media/marks/{SHOW}?season=2")
    with respx.mock(assert_all_called=False) as mock:
        upstream(mock)
        routes = sonarr_season(mock)
        routes["series"].respond(500)
        body = {"items": [{"id": SHOW, "season": 2}], "confirm": True}
        r = await call(app, "POST", "/media/marks/delete", body)
    assert r.json()["failed"] == [
        {"title": "Show, season 2", "reason": "Sonarr could not delete it"}
    ]
    assert not routes["files"].called
    assert await seasons(app) == {1: False, 2: True}


async def test_deleting_the_whole_series_covers_its_marked_seasons(app: FastAPI) -> None:
    await call(app, "PUT", f"/media/marks/{SHOW}?season=2")
    await call(app, "PUT", f"/media/marks/{SHOW}")
    with respx.mock(assert_all_called=False) as mock:
        upstream(mock)
        mock.delete(f"{SONARR}/api/v3/series/5").respond(200)
        body = {"items": [{"id": SHOW, "season": 2}, {"id": SHOW}], "confirm": True}
        r = await call(app, "POST", "/media/marks/delete", body)
    assert r.json()["deleted"] == [{"id": SHOW, "season": None}]
    assert r.json()["freed_bytes"] == 2000
    assert SHOW not in await storage(app)
