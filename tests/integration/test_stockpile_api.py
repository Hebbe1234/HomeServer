from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.models import StockpileAddRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_mcp import connect

NOW = datetime(2027, 1, 7, 8, 0, tzinfo=UTC)  # a Thursday; Saturday is the 9th
RADARR = "http://radarr.test:7878/api/v3"
FILMS = {"Dune": (101, 2021), "Past Lives": (102, 2023), "Anatomy of a Fall": (103, 2023)}


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


def make_settings(database_url: str, **extra: Any) -> Settings:
    return Settings(  # type: ignore[call-arg]
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        radarr_url="http://radarr.test:7878",
        radarr_api_key=SecretStr("k"),
        **{"rainy_stockpile_enabled": True, **extra},
    )


@pytest.fixture
def settings(database_url: str) -> Settings:
    return make_settings(database_url)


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


def seed(session: Session, *, rain: bool = True, disk_percent: float = 40.0) -> None:
    repo = Repository(session)
    hours = [
        {
            "time": f"2027-01-{day:02d}T{h:02d}:00",
            "temp_c": 6.0,
            "precip_mm": 0.6 if rain else 0.0,
            "wind_kmh": 10.0,
        }
        for day in (9, 10)
        for h in range(24)
    ]
    repo.upsert_record(
        Record(
            "weather_forecast",
            "forecast_snapshot",
            "f1",
            {"model": "best_match", "hours": hours},
            NOW - timedelta(hours=1),
        )
    )
    repo.upsert_record(
        Record("gcal", "event_snapshot", "g1", {"events": []}, NOW - timedelta(minutes=10))
    )
    total = 1000 * 1024**3
    repo.upsert_record(
        Record(
            "server",
            "metrics",
            "m1",
            {
                "disks": [
                    {
                        "path": "/data",
                        "total_bytes": total,
                        "used_bytes": total * disk_percent / 100,
                    }
                ]
            },
            NOW - timedelta(minutes=5),
        )
    )
    for i, title in enumerate([*FILMS, "Already Seen", "On The Shelf"]):
        repo.upsert_record(
            Record(
                "letterboxd",
                "film_watchlist",
                f"w{i}",
                {"title": title, "year": 2023, "link": f"https://boxd.it/{i}"},
                NOW - timedelta(days=10 - i),  # Dune is the oldest
            )
        )
    repo.upsert_record(
        Record("letterboxd", "film_watch", "d1", {"title": "Already Seen", "year": 2023}, NOW)
    )
    repo.upsert_record(
        Record(
            "jellyfin", "film", "j1", {"title": "On The Shelf", "year": 2023, "tmdb_id": 999}, NOW
        )
    )
    session.commit()


def mock_radarr(router: respx.MockRouter) -> dict[str, respx.Route]:
    def lookup(request: httpx.Request) -> httpx.Response:
        term = request.url.params["term"]
        for title, (tmdb, year) in FILMS.items():
            if term in (f"{title} {year}", f"tmdb:{tmdb}", f"{title} 2023"):
                return httpx.Response(200, json=[{"title": title, "tmdbId": tmdb, "year": year}])
        return httpx.Response(200, json=[])

    return {
        "lookup": router.get(f"{RADARR}/movie/lookup").mock(side_effect=lookup),
        "profiles": router.get(f"{RADARR}/qualityprofile").respond(json=[{"id": 4}]),
        "roots": router.get(f"{RADARR}/rootfolder").respond(json=[{"path": "/movies"}]),
        "add": router.post(f"{RADARR}/movie").mock(
            side_effect=lambda r: httpx.Response(
                201, json={"id": 500 + int(__import__("json").loads(r.content)["tmdbId"]) % 100}
            )
        ),
    }


async def call(app: FastAPI, method: str, url: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        return await client.request(method, url)


async def test_offer_when_wet_weekend(app: FastAPI, session: Session) -> None:
    seed(session)
    with respx.mock(assert_all_called=False) as router:
        routes = mock_radarr(router)
        body = (await call(app, "GET", "/stockpile")).json()
        assert not routes["add"].called
    offer = body["offer"]
    assert {f["title"] for f in offer["films"]} == set(FILMS)
    assert offer["text"].startswith("Rain on Saturday and Sunday. Add 3 watchlist films")
    assert body["added"] == []
    assert session.query(StockpileAddRow).count() == 0  # nothing stored by a GET


async def test_offer_sees_rain_beyond_the_first_48_hours(app: FastAPI, session: Session) -> None:
    seed(session)
    repo = Repository(session)
    snapshot = repo.list_records("weather_forecast", "forecast_snapshot")[0].payload
    repo.upsert_record(
        Record(
            "weather_forecast",
            "forecast_snapshot",
            "f1",
            {"model": "best_match", "hours": [], "later_hours": snapshot["hours"]},
            NOW - timedelta(hours=1),
        )
    )
    session.commit()
    with respx.mock(assert_all_called=False) as router:
        mock_radarr(router)
        offer = (await call(app, "GET", "/stockpile")).json()["offer"]
    assert offer["text"].startswith("Rain on Saturday and Sunday.")


async def test_empty_when_dry(app: FastAPI, session: Session) -> None:
    seed(session, rain=False)
    with respx.mock(assert_all_called=False) as router:
        mock_radarr(router)
        assert (await call(app, "GET", "/stockpile")).json()["offer"] is None


async def test_empty_when_disk_guard_red(app: FastAPI, session: Session) -> None:
    seed(session, disk_percent=90.0)
    with respx.mock(assert_all_called=False) as router:
        mock_radarr(router)
        assert (await call(app, "GET", "/stockpile")).json()["offer"] is None


async def test_empty_when_disabled(session: Session, clock: FixedClock, database_url: str) -> None:
    seed(session)
    app = create_app(make_settings(database_url, rainy_stockpile_enabled=False), clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    with respx.mock(assert_all_called=False) as router:
        routes = mock_radarr(router)
        assert (await call(app, "GET", "/stockpile")).json()["offer"] is None
        assert (await call(app, "POST", "/stockpile/add")).status_code == 409
        assert not routes["add"].called
    app.state.engine.dispose()


async def test_empty_on_a_monday(app: FastAPI, session: Session, clock: FixedClock) -> None:
    seed(session)
    clock.advance(timedelta(days=-3))
    with respx.mock(assert_all_called=False) as router:
        mock_radarr(router)
        assert (await call(app, "GET", "/stockpile")).json()["offer"] is None


async def test_add_then_offer_is_gone(app: FastAPI, session: Session) -> None:
    seed(session)
    with respx.mock(assert_all_called=False) as router:
        routes = mock_radarr(router)
        resp = await call(app, "POST", "/stockpile/add")
        assert resp.status_code == 200
        assert {f["title"] for f in resp.json()["added"]} == set(FILMS)
        assert routes["add"].call_count == 3
        again = (await call(app, "GET", "/stockpile")).json()
    assert again["offer"] is None
    assert {f["title"] for f in again["added"]} == set(FILMS)
    rows = session.query(StockpileAddRow).all()
    assert {r.status for r in rows} == {"added"}
    assert {r.tmdb_id for r in rows} == {101, 102, 103}


async def test_add_without_offer_conflicts(app: FastAPI, session: Session) -> None:
    seed(session, rain=False)
    with respx.mock(assert_all_called=False) as router:
        routes = mock_radarr(router)
        assert (await call(app, "POST", "/stockpile/add")).status_code == 409
        assert not routes["add"].called


def _added(session: Session, *tmdb: int) -> None:
    for t in tmdb:
        session.add(
            StockpileAddRow(
                batch="2027-01-07",
                tmdb_id=t,
                radarr_id=t - 90,
                title=f"Film {t}",
                size_gb=5.0,
                status="added",
                added_at=NOW - timedelta(hours=2),
            )
        )
    session.commit()


async def test_undo_removes_only_films_not_downloaded(app: FastAPI, session: Session) -> None:
    seed(session)
    _added(session, 101, 102)
    with respx.mock(assert_all_called=False) as router:
        router.get(f"{RADARR}/movie/11").respond(json={"id": 11, "hasFile": False})
        router.get(f"{RADARR}/movie/12").respond(json={"id": 12, "hasFile": True, "sizeOnDisk": 9})
        put = router.put(f"{RADARR}/movie/11").respond(json={})
        delete = router.delete(f"{RADARR}/movie/11").respond(200)
        body = (await call(app, "POST", "/stockpile/undo")).json()
        assert put.called and delete.called
    assert body["undone"] == ["Film 101"]
    assert body["kept"] == ["Film 102"]
    status = {r.tmdb_id: r.status for r in session.query(StockpileAddRow)}
    assert status == {101: "undone", 102: "kept"}
    with respx.mock(assert_all_called=False) as router:
        mock_radarr(router)
        assert (await call(app, "GET", "/stockpile")).json()["added"] == []


async def test_undo_with_nothing_to_undo(app: FastAPI, session: Session) -> None:
    seed(session)
    assert (await call(app, "POST", "/stockpile/undo")).status_code == 409


async def test_mcp_get_stockpile(app: FastAPI, session: Session) -> None:
    seed(session)
    with respx.mock(assert_all_called=False) as router:
        mock_radarr(router)
        async with connect(app) as client:
            result = await client.call_tool("get_stockpile", {})
    assert result.structured_content is not None
    assert result.structured_content["offer"]["films"][0]["title"] in FILMS
