from datetime import UTC, datetime, timedelta

import httpx
import respx
from sqlalchemy.orm import Session

from homeserver.sources.base import run_source
from homeserver.sources.weather.forecast import MODELS, WeatherForecastSource
from homeserver.sources.weather.source import WeatherSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

URL = "https://api.open-meteo.com/v1/forecast"
NOW = datetime(2026, 11, 29, 3, 20, tzinfo=UTC)


def _body() -> dict[str, object]:
    base = datetime(2026, 11, 29, tzinfo=UTC)
    return {
        "hourly": {
            "time": [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(72)],
            "temperature_2m": [1.0] * 72,
            "precipitation": [0.0] * 72,
            "wind_speed_10m": [4.0] * 72,
        }
    }


async def test_snapshots_are_stored_idempotently_and_a_failing_model_is_reported(
    session: Session,
) -> None:
    repo = Repository(session)
    source = WeatherForecastSource(57.0, 9.9, 1440, 1560, clock=lambda: NOW)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("models") == "ecmwf_ifs025":
            return httpx.Response(500)
        return httpx.Response(200, json=_body())

    with respx.mock:
        respx.get(URL).mock(side_effect=handler)
        respx.get("https://archive-api.open-meteo.com/v1/archive").respond(
            json={
                "hourly": {
                    "time": [],
                    "temperature_2m": [],
                    "precipitation": [],
                    "wind_speed_10m": [],
                }
            }
        )
        await run_source(source, repo, FixedClock(NOW))
        await run_source(source, repo, FixedClock(NOW + timedelta(hours=1)))

    stored = repo.list_records("weather_forecast", "forecast_snapshot")
    assert {r.external_id for r in stored} == {
        f"{m}-2026-11-29" for m in MODELS if m != "ecmwf_ifs025"
    }
    assert len(stored[0].payload["hours"]) == 48
    status = repo.get_status("weather_forecast")
    assert status is not None
    assert status.last_success is not None
    assert status.last_error is not None and "ecmwf_ifs025" in status.last_error


async def test_weather_record_stores_and_reloads_daily_light(session: Session) -> None:
    body = {
        "current": {
            "time": "2026-12-04T10:00",
            "temperature_2m": 3.0,
            "weather_code": 3,
            "wind_speed_10m": 9.0,
        },
        "daily": {
            "time": ["2026-12-04"],
            "sunrise": ["2026-12-04T07:40"],
            "sunset": ["2026-12-04T14:35"],
            "daylight_duration": [24900.0],
        },
    }
    repo = Repository(session)
    with respx.mock:
        respx.get(URL).respond(json=body)
        await run_source(WeatherSource(57.0, 9.9, 15, 45), repo, FixedClock(NOW))

    stored = repo.list_records("weather", "current")
    assert stored[0].payload["daily"] == [
        {
            "date": "2026-12-04",
            "sunrise": "2026-12-04T07:40:00+00:00",
            "sunset": "2026-12-04T14:35:00+00:00",
            "daylight_seconds": 24900.0,
        }
    ]
