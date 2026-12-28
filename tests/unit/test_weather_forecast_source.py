from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.weather.forecast import (
    MODELS,
    ForecastFetchError,
    WeatherForecastSource,
    fetch_model_forecast,
)

URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
NOW = datetime(2026, 11, 29, 3, 20, tzinfo=UTC)


def archive_body(days: int = 2, missing_last: int = 0) -> dict[str, Any]:
    base = datetime(2026, 11, 24, tzinfo=UTC)
    n = days * 24
    times = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(n)]
    temp: list[float | None] = [2.0] * n
    for i in range(missing_last):
        temp[n - 1 - i] = None
    return {
        "hourly": {
            "time": times,
            "temperature_2m": temp,
            "precipitation": [0.0] * n,
            "wind_speed_10m": [6.0] * n,
        }
    }


def body(hours: int = 72) -> dict[str, Any]:
    base = datetime(2026, 11, 29, tzinfo=UTC)
    times = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(hours)]
    return {
        "hourly": {
            "time": times,
            "temperature_2m": [float(h) for h in range(hours)],
            "precipitation": [0.1] * hours,
            "wind_speed_10m": [5.0] * hours,
        }
    }


async def test_fetch_model_forecast_keeps_next_48_hours_from_the_current_hour() -> None:
    with respx.mock:
        route = respx.get(URL).respond(json=body())
        async with httpx.AsyncClient() as client:
            snap = await fetch_model_forecast(client, 57.0, 9.9, "dmi_seamless", NOW)
    assert len(snap["hours"]) == 48
    assert snap["hours"][0] == {
        "time": "2026-11-29T03:00",
        "temp_c": 3.0,
        "precip_mm": 0.1,
        "wind_kmh": 5.0,
    }
    assert snap["model"] == "dmi_seamless"
    params = route.calls.last.request.url.params
    assert params["models"] == "dmi_seamless"
    assert params["timezone"] == "UTC"


async def test_hours_after_the_first_48_are_kept_apart_up_to_120() -> None:
    with respx.mock:
        route = respx.get(URL).respond(json=body(hours=144))
        async with httpx.AsyncClient() as client:
            snap = await fetch_model_forecast(client, 57.0, 9.9, "best_match", NOW)
    assert route.calls.last.request.url.params["forecast_days"] == "6"
    assert len(snap["hours"]) == 48
    assert len(snap["later_hours"]) == 72
    assert snap["hours"][-1]["time"] == "2026-12-01T02:00"
    assert snap["later_hours"][0]["time"] == "2026-12-01T03:00"
    assert snap["later_hours"][-1]["time"] == "2026-12-04T02:00"


async def test_best_match_sends_no_models_param() -> None:
    with respx.mock:
        route = respx.get(URL).respond(json=body())
        async with httpx.AsyncClient() as client:
            await fetch_model_forecast(client, 57.0, 9.9, "best_match", NOW)
    assert "models" not in route.calls.last.request.url.params


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, content=b"<html>"), httpx.Response(200, json={})],
)
async def test_bad_responses_raise_without_leaking_coordinates(response: httpx.Response) -> None:
    with respx.mock:
        respx.get(URL).mock(return_value=response)
        async with httpx.AsyncClient() as client:
            with pytest.raises(ForecastFetchError) as info:
                await fetch_model_forecast(client, 57.123, 9.456, "ecmwf_ifs025", NOW)
    assert "57.123" not in str(info.value)


async def test_source_stores_one_record_per_model_per_day() -> None:
    source = WeatherForecastSource(57.0, 9.9, 1440, 1560, clock=lambda: NOW)
    with respx.mock:
        route = respx.get(URL).respond(json=body())
        respx.get(ARCHIVE).respond(json=archive_body())
        records = await source.fetch()
        again = await source.fetch()
    assert route.call_count == 2 * len(MODELS)  # exactly one request per model per run
    snapshots = [r for r in records if r.kind == "forecast_snapshot"]
    assert {r.external_id for r in snapshots} == {f"{m}-2026-11-29" for m in MODELS}
    assert {r.external_id for r in records} == {r.external_id for r in again}
    assert all(r.source == "weather_forecast" for r in records)
    assert all(r.observed_at == NOW for r in snapshots)
    assert source.partial_error is None


async def test_failing_model_does_not_block_the_others() -> None:
    source = WeatherForecastSource(57.0, 9.9, 1440, 1560, clock=lambda: NOW)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("models") == "dmi_seamless":
            return httpx.Response(503)
        return httpx.Response(200, json=body())

    with respx.mock:
        respx.get(URL).mock(side_effect=handler)
        respx.get(ARCHIVE).respond(json=archive_body())
        records = [r for r in await source.fetch() if r.kind == "forecast_snapshot"]
    assert {r.payload["model"] for r in records} == set(MODELS) - {"dmi_seamless"}
    assert source.partial_error is not None
    assert "dmi_seamless" in source.partial_error


async def test_all_models_failing_raises() -> None:
    source = WeatherForecastSource(57.0, 9.9, 1440, 1560, clock=lambda: NOW)
    with respx.mock:
        respx.get(URL).respond(status_code=500)
        respx.get(ARCHIVE).respond(json=archive_body())
        with pytest.raises(ForecastFetchError):
            await source.fetch()


async def test_observations_cover_days_at_least_3_days_old_and_skip_unavailable_hours() -> None:
    source = WeatherForecastSource(57.0, 9.9, 1440, 1560, clock=lambda: NOW)
    with respx.mock:
        respx.get(URL).respond(json=body())
        route = respx.get(ARCHIVE).respond(json=archive_body(missing_last=3))
        records = await source.fetch()
    params = route.calls.last.request.url.params
    assert params["end_date"] == "2026-11-26" and params["start_date"] == "2026-11-17"
    observed = {r.external_id: r for r in records if r.kind == "observed_hours"}
    assert set(observed) == {"2026-11-24", "2026-11-25"}
    assert len(observed["2026-11-24"].payload["hours"]) == 24
    assert len(observed["2026-11-25"].payload["hours"]) == 21
    assert observed["2026-11-24"].payload["hours"][0] == {
        "time": "2026-11-24T00:00",
        "temp_c": 2.0,
        "precip_mm": 0.0,
        "wind_kmh": 6.0,
    }


async def test_failing_archive_is_reported_but_snapshots_are_kept() -> None:
    source = WeatherForecastSource(57.123, 9.9, 1440, 1560, clock=lambda: NOW)
    with respx.mock:
        respx.get(URL).respond(json=body())
        respx.get(ARCHIVE).respond(status_code=500)
        records = await source.fetch()
    assert {r.kind for r in records} == {"forecast_snapshot"}
    assert source.partial_error is not None and "observations" in source.partial_error
