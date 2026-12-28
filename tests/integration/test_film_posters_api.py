from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
META = "https://api.themoviedb.org/3/movie/7"
IMAGE = "https://image.tmdb.org/t/p/w342/abc.jpg"


@pytest.fixture
def settings(database_url: str, tmp_path: Path) -> Settings:
    return Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        tmdb_api_key=SecretStr("k"),
        media_poster_dir=str(tmp_path),
    )


@pytest.fixture
def app(settings: Settings, session: Session) -> Iterator[FastAPI]:
    app = create_app(settings)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def known(session: Session, source: str = "streaming", kind: str = "film_streaming") -> None:
    Repository(session).upsert_record(Record(source, kind, "x", {"tmdb_id": 7}, NOW))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


@pytest.mark.parametrize(
    ("source", "kind"), [("streaming", "film_streaming"), ("letterboxd", "film_watch")]
)
async def test_poster_is_fetched_once_then_served_from_disk(
    app: FastAPI, session: Session, source: str, kind: str
) -> None:
    known(session, source, kind)
    with respx.mock(assert_all_called=True) as mock:
        meta = mock.get(META).respond(json={"poster_path": "/abc.jpg"})
        image = mock.get(IMAGE).respond(content=b"jpg", headers={"content-type": "image/jpeg"})
        first = await get(app, "/films/poster/7")
        second = await get(app, "/films/poster/7")

    assert (first.status_code, first.content) == (200, b"jpg")
    assert (second.status_code, second.content) == (200, b"jpg")
    assert first.headers["cache-control"] == "max-age=86400"
    assert (meta.call_count, image.call_count) == (1, 1)


async def test_only_films_the_hub_knows_are_looked_up(app: FastAPI) -> None:
    with respx.mock:  # any outgoing request would fail the test
        response = await get(app, "/films/poster/7")

    assert response.status_code == 404


@pytest.mark.parametrize("answer", [{"poster_path": None}, {"poster_path": "../evil"}])
async def test_404_without_a_usable_poster(
    app: FastAPI, session: Session, answer: dict[str, str | None]
) -> None:
    known(session)
    with respx.mock:
        respx.get(META).respond(json=answer)
        response = await get(app, "/films/poster/7")

    assert response.status_code == 404


async def test_502_when_tmdb_fails_and_the_key_stays_out(app: FastAPI, session: Session) -> None:
    known(session)
    with respx.mock:
        respx.get(META).respond(500)
        response = await get(app, "/films/poster/7")

    assert response.status_code == 502
    assert response.json() == {"detail": "poster unavailable"}


async def test_overview_is_fetched_once_then_served_from_disk(
    app: FastAPI, session: Session
) -> None:
    known(session)
    with respx.mock:
        meta = respx.get(META).respond(json={"overview": "Two strangers meet in Tokyo."})
        first = await get(app, "/films/overview/7")
        second = await get(app, "/films/overview/7")

    assert first.json() == second.json() == {"overview": "Two strangers meet in Tokyo."}
    assert meta.call_count == 1


async def test_overview_is_null_when_tmdb_has_none(app: FastAPI, session: Session) -> None:
    known(session)
    with respx.mock:
        respx.get(META).respond(json={"overview": ""})
        response = await get(app, "/films/overview/7")

    assert response.json() == {"overview": None}


async def test_overview_only_for_films_the_hub_knows(app: FastAPI) -> None:
    with respx.mock:  # any outgoing request would fail the test
        response = await get(app, "/films/overview/7")

    assert response.status_code == 404


async def test_overview_502_when_tmdb_fails(app: FastAPI, session: Session) -> None:
    known(session)
    with respx.mock:
        respx.get(META).respond(500)
        response = await get(app, "/films/overview/7")

    assert response.status_code == 502
    assert response.json() == {"detail": "description unavailable"}
