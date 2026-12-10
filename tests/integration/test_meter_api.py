from datetime import UTC, date, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
FIRST = date(2026, 9, 1)
LAST = date(2026, 12, 8)


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def _temp(day: date) -> float:
    # a wobble that is not collinear with the calendar, colder in December than in November
    return (-4.0 if day.month == 12 else 6.0) + (day.toordinal() * 7 % 9) - 4


def _seed(session: Session) -> None:
    repo = Repository(session)
    day = FIRST
    while day <= LAST + timedelta(days=1):
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        hours = [
            {"time": (start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M"), "temp_c": _temp(day)}
            for h in range(24)
        ]
        repo.upsert_record(
            Record(
                "weather_forecast",
                "observed_hours",
                day.isoformat(),
                {"day": day.isoformat(), "hours": hours},
                start,
            )
        )
        if day <= LAST:
            total = 8.0 + 1.5 * max(0.0, 17.0 - _temp(day))
            repo.upsert_record(
                Record(
                    "meter",
                    "meter_day",
                    day.isoformat(),
                    {"day": day.isoformat(), "kwh": [total / 24] * 24},
                    datetime(day.year, day.month, day.day, tzinfo=UTC),
                )
            )
        at = start + timedelta(hours=12)
        repo.upsert_record(
            Record(
                "electricity",
                "spot_price",
                at.isoformat(),
                {"area": "DK1", "dkk_per_kwh": 1.0},
                at,
            )
        )
        day += timedelta(days=1)
    repo.upsert_record(
        Record(
            "meter",
            "meter_charges",
            "current",
            {"tariffs": [{"name": "net", "hourly": [0.5] * 24}], "subscriptions": [], "fees": []},
            NOW,
        )
    )
    session.flush()


async def _get(app: FastAPI) -> dict[str, object]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        response = await client.get("/meter")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


async def test_meter_without_data_is_insufficient(database_url: str, session: Session) -> None:
    body = await _get(_app(database_url, session))
    assert body["status"] == "insufficient_data"
    assert body["line"] is None
    assert body["forecast_month_dkk"] is None


async def test_meter_forecasts_the_month_and_builds_the_line(
    database_url: str, session: Session
) -> None:
    _seed(session)
    body = await _get(_app(database_url, session))
    assert body["status"] == "ok"
    assert body["data_to"] == "2026-12-08"
    assert body["weak_fit"] is False
    assert body["tariff_included"] is True
    assert body["slope_kwh_per_degree"] is not None
    assert abs(float(str(body["slope_kwh_per_degree"])) - 1.5) < 0.05
    baseline = body["baseline"]
    assert isinstance(baseline, dict) and baseline["label"] == "last month"
    forecast = float(str(body["forecast_month_dkk"]))
    assert float(str(body["low_dkk"])) <= forecast <= float(str(body["high_dkk"]))
    # December is colder than November, so the month costs more than the baseline
    assert forecast > baseline["month_dkk"] * 1.1
    line = body["line"]
    assert isinstance(line, str) and line.startswith("Electricity: month ends about ")
    assert "over last month" in line
