from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.shelf_trim import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_shelf_trim
from homeserver.shelf_trim import GB
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_shelf_trim_api import inventory, jellyfin

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
RADARR = "http://radarr.test"
SONARR = "http://sonarr.test"


def make_settings(database_url: str, radarr: bool = True) -> Settings:
    return Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        radarr_url=RADARR if radarr else None,
        radarr_api_key=SecretStr("rk") if radarr else None,
        sonarr_url=SONARR,
        sonarr_api_key=SecretStr("sk"),
    )


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = create_app(make_settings(database_url), clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def seed(session: Session) -> None:
    inventory(session, "radarr:1", "Big Never", 40, tmdb=1)
    inventory(session, "radarr:2", "Other Never", 20, tmdb=2)
    inventory(session, "sonarr:5", "Some Show", 15)
    jellyfin(session, "Big Never", 1, False, None)
    jellyfin(session, "Other Never", 2, False, None)
    Repository(session).mark_success("arr", NOW - timedelta(minutes=10))
    session.flush()


async def post(app: FastAPI, key: str, body: dict[str, object]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post(f"/shelf-trim/{key}/decision", json=body)


def titles(session: Session, database_url: str, when: datetime = NOW) -> list[str]:
    r = get_shelf_trim(Repository(session), make_settings(database_url), FixedClock(when))
    assert r is not None
    return [c.title for c in r.trim.candidates]


async def test_remove_without_confirm_calls_nothing(app: FastAPI, session: Session) -> None:
    seed(session)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.delete(url__startswith=RADARR).mock(return_value=httpx.Response(200))
        r = await post(app, "radarr:1", {"decision": "remove"})
    assert r.status_code == 400
    assert route.call_count == 0
    assert Repository(session).list_shelf_removals() == []


async def test_remove_with_confirm_deletes_files_and_logs(
    app: FastAPI, session: Session, database_url: str
) -> None:
    seed(session)
    with respx.mock() as mock:
        route = mock.delete(f"{RADARR}/api/v3/movie/1").mock(return_value=httpx.Response(200))
        r = await post(app, "radarr:1", {"decision": "remove", "confirm": True})
    assert r.status_code == 200
    assert r.json()["freed_gb"] == 40.0
    assert route.calls[0].request.url.params["deleteFiles"] == "true"
    assert route.calls[0].request.headers["X-Api-Key"] == "rk"
    [log] = Repository(session).list_shelf_removals()
    assert log.key == "radarr:1" and log.title == "Big Never" and log.freed_bytes == 40 * GB
    assert "Big Never" not in titles(session, database_url)


async def test_sonarr_remove_uses_the_series_endpoint(app: FastAPI, session: Session) -> None:
    seed(session)
    with respx.mock() as mock:
        route = mock.delete(f"{SONARR}/api/v3/series/5").mock(return_value=httpx.Response(200))
        r = await post(app, "sonarr:5", {"decision": "remove", "confirm": True})
    assert r.status_code == 200 and route.call_count == 1


async def test_failed_delete_records_nothing(app: FastAPI, session: Session) -> None:
    seed(session)
    with respx.mock() as mock:
        mock.delete(f"{RADARR}/api/v3/movie/1").mock(return_value=httpx.Response(500))
        r = await post(app, "radarr:1", {"decision": "remove", "confirm": True})
    assert r.status_code == 502
    assert "rk" not in r.text.replace("radarr", "")
    assert Repository(session).list_shelf_removals() == []
    assert Repository(session).shelf_hidden_keys(NOW) == set()


async def test_unconfigured_service_is_503_and_unknown_key_404(
    app: FastAPI, session: Session
) -> None:
    seed(session)
    assert (await post(app, "radarr:99", {"decision": "keep"})).status_code == 404
    assert (await post(app, "radarr:1", {"decision": "bogus"})).status_code == 422


async def test_keep_hides_permanently(app: FastAPI, session: Session, database_url: str) -> None:
    seed(session)
    r = await post(app, "radarr:1", {"decision": "keep"})
    assert r.status_code == 200
    assert "Big Never" not in titles(session, database_url)
    assert "Big Never" not in titles(session, database_url, NOW + timedelta(days=3650))
    assert Repository(session).list_shelf_removals() == []


async def test_remind_snoozes_thirty_days(
    app: FastAPI, session: Session, database_url: str
) -> None:
    seed(session)
    r = await post(app, "radarr:1", {"decision": "remind"})
    assert r.status_code == 200
    assert "Big Never" not in titles(session, database_url, NOW + timedelta(days=29))
    assert "Big Never" in titles(session, database_url, NOW + timedelta(days=31))
