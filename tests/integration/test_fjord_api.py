from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)  # Wednesday; last full week is 30 Nov - 6 Dec


def _app(database_url: str, session: Session, now: datetime = NOW) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(now))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def _obs(station: str, parameter: str, at: datetime, value: float) -> Record:
    return Record(
        "fjord",
        "observation",
        f"{station}:{parameter}:{at.isoformat()}",
        {"station": station, "parameter": parameter, "value": value},
        at,
    )


def _seed(session: Session, latest: float, age: timedelta = timedelta(minutes=10)) -> None:
    repo = Repository(session)
    repo.upsert_record(_obs("20302", "sea_reg", datetime(2026, 11, 3, 12, tzinfo=UTC), 80.0))
    repo.upsert_record(_obs("20302", "sea_reg", datetime(2026, 11, 20, 12, tzinfo=UTC), -35.0))
    repo.upsert_record(_obs("20423", "tw", datetime(2026, 11, 8, 12, tzinfo=UTC), 6.0))
    repo.upsert_record(_obs("20423", "tw", datetime(2026, 11, 9, 12, tzinfo=UTC), 7.0))
    repo.upsert_record(_obs("20302", "sea_reg", NOW - age, latest))
    repo.upsert_record(_obs("20423", "tw", NOW - age, 4.5))


async def _get(app: FastAPI, path: str, params: dict[str, str] | None = None) -> dict[str, object]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        response = await client.get(path, params=params)
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


async def test_fjord_unknown_without_data(database_url: str, session: Session) -> None:
    body = await _get(_app(database_url, session), "/fjord")
    assert body["status"] == "unknown" and body["line"] is None and body["unusual"] is False


async def test_fjord_uses_the_fixed_limit_while_history_is_thin(
    database_url: str, session: Session
) -> None:
    repo = Repository(session)
    repo.upsert_record(_obs("20302", "sea_reg", datetime(2026, 12, 2, 12, tzinfo=UTC), 90.0))
    repo.upsert_record(_obs("20302", "sea_reg", NOW - timedelta(minutes=10), 112.0))
    body = await _get(_app(database_url, session), "/fjord")
    assert body["unusual"] is True and body["basis"] == "limit"
    assert body["threshold_cm"] == 100.0


async def test_fjord_switches_to_the_percentile_with_30_days(
    database_url: str, session: Session
) -> None:
    _seed(session, 112.0)
    body = await _get(_app(database_url, session), "/fjord")
    assert body["status"] == "ok"
    assert body["unusual"] is True and body["basis"] == "percentile"
    assert body["threshold_cm"] == 77.7
    assert body["line"] == "High water in the fjord: +112 cm at Alborg Ost"
    assert body["water_temperature_c"] == 4.5
    assert body["month"] == {
        "month": "2026-12",
        "high_cm": 112.0,
        "low_cm": 112.0,
        "mean_water_temperature_c": 4.5,
    }


async def test_fjord_has_no_line_when_normal(database_url: str, session: Session) -> None:
    _seed(session, 40.0)
    body = await _get(_app(database_url, session), "/fjord")
    assert body["status"] == "ok" and body["unusual"] is False and body["line"] is None


async def test_fjord_stale_data_gives_no_line(database_url: str, session: Session) -> None:
    _seed(session, 150.0, age=timedelta(hours=3))
    body = await _get(_app(database_url, session), "/fjord")
    assert body["status"] == "stale"
    assert body["line"] is None and body["unusual"] is False


async def test_review_has_the_month_line_only_in_the_first_review_of_a_month(
    database_url: str, session: Session
) -> None:
    _seed(session, 40.0)
    app = _app(database_url, session)

    first = await _get(app, "/weekly-review", {"week_start": "2026-11-30"})
    second = await _get(app, "/weekly-review", {"week_start": "2026-11-23"})
    later = await _get(app, "/weekly-review", {"week_start": "2026-12-07"})

    assert first["fjord_line"] == (
        "Fjord in November: highest +80 cm, lowest -35 cm, water 6.5 C on average"
    )
    assert second["fjord_line"] is None
    assert later["fjord_line"] is None
