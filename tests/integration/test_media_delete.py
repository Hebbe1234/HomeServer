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
                    stored(SHOW, "series", "Show", 2000),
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
    body = {"ids": [FILM]}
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
        r = await call(app, "POST", "/media/marks/delete", {"ids": [FILM, STRAY], "confirm": True})
    assert r.json() == {"deleted": [FILM], "failed": [], "freed_bytes": 3000}
    assert film.called and not show.called
    assert film.calls[0].request.url.params["deleteFiles"] == "true"
    assert await storage(app) == {SHOW: True, STRAY: False}


async def test_unmatched_and_failing_titles_stay_marked(app: FastAPI) -> None:
    await call(app, "PUT", f"/media/marks/{STRAY}")
    await call(app, "PUT", f"/media/marks/{SHOW}")
    with respx.mock(assert_all_called=False) as mock:
        upstream(mock)
        mock.delete(f"{SONARR}/api/v3/series/5").respond(500)
        r = await call(app, "POST", "/media/marks/delete", {"ids": [STRAY, SHOW], "confirm": True})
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
        r = await call(app, "POST", "/media/marks/delete", {"ids": [FILM], "confirm": True})
    assert r.status_code == 502
