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
NOW = datetime(2026, 11, 29, 3, 20, tzinfo=UTC)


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
        records = await source.fetch()
        again = await source.fetch()
    assert route.call_count == 2 * len(MODELS)  # exactly one request per model per run
    assert {r.external_id for r in records} == {f"{m}-2026-11-29" for m in MODELS}
    assert {r.external_id for r in records} == {r.external_id for r in again}
    assert all(r.kind == "forecast_snapshot" and r.source == "weather_forecast" for r in records)
    assert all(r.observed_at == NOW for r in records)
    assert source.partial_error is None


async def test_failing_model_does_not_block_the_others() -> None:
    source = WeatherForecastSource(57.0, 9.9, 1440, 1560, clock=lambda: NOW)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("models") == "dmi_seamless":
            return httpx.Response(503)
        return httpx.Response(200, json=body())

    with respx.mock:
        respx.get(URL).mock(side_effect=handler)
        records = await source.fetch()
    assert {r.payload["model"] for r in records} == set(MODELS) - {"dmi_seamless"}
    assert source.partial_error is not None
    assert "dmi_seamless" in source.partial_error


async def test_all_models_failing_raises() -> None:
    source = WeatherForecastSource(57.0, 9.9, 1440, 1560, clock=lambda: NOW)
    with respx.mock:
        respx.get(URL).respond(status_code=500)
        with pytest.raises(ForecastFetchError):
            await source.fetch()
