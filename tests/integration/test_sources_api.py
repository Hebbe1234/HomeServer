from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import respx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import SourceRegistry, run_source
from homeserver.sources.weather.source import WeatherSource
from homeserver.store.models import FieldFillRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

URL = "https://api.open-meteo.com/v1/forecast"
T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def source(settings: Settings) -> WeatherSource:
    return WeatherSource(
        settings.home_lat,
        settings.home_lon,
        settings.weather_interval_minutes,
        settings.weather_max_age_minutes,
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0)


@pytest.fixture
def app(
    settings: Settings, session: Session, clock: FixedClock, source: WeatherSource
) -> Iterator[FastAPI]:
    registry = SourceRegistry()
    registry.register(source)
    app = create_app(settings, registry=registry, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def get_sources(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/sources")


def ok_payload() -> dict[str, object]:
    return {
        "current": {
            "time": "2026-11-22T10:00",
            "temperature_2m": 7.4,
            "weather_code": 3,
            "wind_speed_10m": 12.6,
        }
    }


async def test_sources_lists_registered_source_that_never_ran(app: FastAPI) -> None:
    response = await get_sources(app)

    assert response.status_code == 200
    assert response.json() == [
        {
            "source": "weather",
            "last_success": None,
            "last_error": None,
            "last_attempt": None,
            "stale": True,
        }
    ]


async def test_sources_shows_fresh_success(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=ok_payload())
        await run_source(source, Repository(session), clock)

    [entry] = (await get_sources(app)).json()

    assert entry["last_success"] == "2026-11-22T10:00:00Z"
    assert entry["last_attempt"] == "2026-11-22T10:00:00Z"
    assert entry["stale"] is False
    assert entry["last_error"] is None


async def test_sources_shows_stale_and_failing_source(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=ok_payload())
        await run_source(source, Repository(session), clock)
        clock.advance(timedelta(hours=2))
        respx.get(URL).respond(status_code=503)
        await run_source(source, Repository(session), clock)

    [entry] = (await get_sources(app)).json()

    assert entry["stale"] is True
    assert "503" in entry["last_error"]
    assert entry["last_success"] == "2026-11-22T10:00:00Z"
    assert entry["last_attempt"] == "2026-11-22T12:00:00Z"


async def test_sources_omits_unregistered_source_status(app: FastAPI, session: Session) -> None:
    Repository(session).mark_success("ghost", T0)

    names = [e["source"] for e in (await get_sources(app)).json()]

    assert names == ["weather"]


async def test_gaps_reports_missing_unknown_and_permanent_days(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    # Weather is polled but cannot be fetched again later: gaps are permanent.
    for hour in range(0, 24):
        repo.add_run("weather", T0 - timedelta(days=1) + timedelta(hours=hour - 10), True, 1, None)
    session.flush()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/sources/gaps", params={"days": 4})
        bad = await client.get("/sources/gaps", params={"days": 0})

    assert response.status_code == 200
    body = response.json()
    [weather] = body["sources"]
    assert weather["source"] == "weather"
    assert weather["replayable"] is False
    states = {d["day"]: d["state"] for d in weather["days"]}
    # The range starts on the first day with any data, so no leading unknown days.
    assert "unknown" not in states.values()
    assert body["days"] == 2
    assert "permanent" in states.values()
    assert "unknown" not in weather["counts"]
    assert bad.status_code == 422


async def test_sources_has_no_warning_key_when_healthy(app: FastAPI) -> None:
    [entry] = (await get_sources(app)).json()
    assert "field_warnings" not in entry


async def test_sources_shows_field_warnings(app: FastAPI, session: Session) -> None:
    for back in range(1, 35):
        session.add(
            FieldFillRow(
                source="weather",
                field="temperature",
                day=date(2026, 11, 22) - timedelta(days=back),
                filled=0 if back <= 3 else 97,
                total=100,
            )
        )
    session.flush()

    [entry] = (await get_sources(app)).json()

    [warning] = entry["field_warnings"]
    assert warning["text"] == "weather: temperature empty for 3 days, was 97% filled"
    assert (warning["field"], warning["days"], warning["baseline"]) == ("temperature", 3, 0.97)


async def test_sources_notes_an_old_ark_zim_and_stays_silent_for_a_fresh_one(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    from homeserver.sources.ark.source import ArkSource
    from homeserver.sources.base import Record

    registry = SourceRegistry()
    registry.register(ArkSource("http://kiwix:8080", 1440, 2880))
    app = create_app(settings, registry=registry, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    repo = Repository(session)

    def book(name: str, zim: date) -> Record:
        return Record(
            "ark",
            "book",
            f"ark:{name}",
            {"name": name, "size_bytes": 1, "article_count": 1, "zim_date": zim.isoformat()},
            datetime.combine(zim, datetime.min.time(), tzinfo=UTC),
        )

    repo.upsert_record(book("fresh", date(2026, 11, 1)))
    session.flush()
    [entry] = (await get_sources(app)).json()
    assert entry["source"] == "ark" and "notes" not in entry

    repo.upsert_record(book("old", date(2026, 8, 1)))
    session.flush()
    [entry] = (await get_sources(app)).json()
    assert entry["notes"] == ["zim older than 90 days: old (2026-08-01)"]
    app.state.engine.dispose()
