import logging
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
import respx

from homeserver.sources.base import run_source
from homeserver.sources.weather.client import WeatherFetchError, fetch_current
from homeserver.sources.weather.source import WeatherSource

URL = "https://api.open-meteo.com/v1/forecast"

GOOD: dict[str, Any] = {
    "current": {
        "time": "2026-11-22T10:00",
        "temperature_2m": 7.4,
        "weather_code": 3,
        "wind_speed_10m": 12.6,
        "cloud_cover": 35,
    },
    "hourly": {
        "time": ["2026-11-22T10:00", "2026-11-22T11:00", "2026-11-22T12:00"],
        "cloud_cover": [35, None, 80],
    },
}


async def test_fetch_current_parses_open_meteo_response() -> None:
    with respx.mock:
        route = respx.get(URL).respond(json=GOOD)
        async with httpx.AsyncClient() as client:
            obs = await fetch_current(client, 55.68, 12.57)

    assert obs.observed_at == datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
    assert obs.observed_at.tzinfo is not None
    assert obs.temperature_c == 7.4
    assert obs.wind_kmh == 12.6
    assert obs.weather_code == 3
    params = route.calls.last.request.url.params
    assert params["current"] == "temperature_2m,weather_code,wind_speed_10m,cloud_cover"
    assert params["hourly"] == "cloud_cover"
    assert params["forecast_hours"] == "48"
    assert obs.cloud_cover_pct == 35.0
    assert obs.cloud_hours == (
        ("2026-11-22T10:00:00+00:00", 35.0),
        ("2026-11-22T12:00:00+00:00", 80.0),
    )
    assert params["timezone"] == "UTC"
    assert params["latitude"] == "55.68"
    assert params["longitude"] == "12.57"


async def test_fetch_current_raises_on_500() -> None:
    with respx.mock:
        respx.get(URL).respond(status_code=500)
        async with httpx.AsyncClient() as client:
            with pytest.raises(WeatherFetchError):
                await fetch_current(client, 55.68, 12.57)


async def test_fetch_current_raises_on_timeout() -> None:
    with respx.mock:
        respx.get(URL).mock(side_effect=httpx.ReadTimeout("slow"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(WeatherFetchError):
                await fetch_current(client, 55.68, 12.57)


async def test_fetch_current_raises_on_missing_field() -> None:
    bad = {"current": {k: v for k, v in GOOD["current"].items() if k != "wind_speed_10m"}}
    with respx.mock:
        respx.get(URL).respond(json=bad)
        async with httpx.AsyncClient() as client:
            with pytest.raises(WeatherFetchError, match="wind_speed_10m"):
                await fetch_current(client, 55.68, 12.57)


async def test_fetch_current_raises_on_non_json_body() -> None:
    with respx.mock:
        respx.get(URL).respond(content=b"<html>oops</html>")
        async with httpx.AsyncClient() as client:
            with pytest.raises(WeatherFetchError):
                await fetch_current(client, 55.68, 12.57)


async def test_fetch_error_message_does_not_leak_coordinates() -> None:
    with respx.mock:
        respx.get(URL).respond(status_code=503)
        async with httpx.AsyncClient() as client:
            with pytest.raises(WeatherFetchError) as info:
                await fetch_current(client, 55.68, 12.57)

    message = str(info.value)
    assert "503" in message
    assert "55.68" not in message
    assert "12.57" not in message
    assert "latitude" not in message


async def test_connect_error_message_does_not_leak_coordinates() -> None:
    request_url = f"{URL}?latitude=55.68&longitude=12.57"
    exc = httpx.ConnectError("cannot reach " + request_url)
    with respx.mock:
        respx.get(URL).mock(side_effect=exc)
        async with httpx.AsyncClient() as client:
            with pytest.raises(WeatherFetchError) as info:
                await fetch_current(client, 55.68, 12.57)

    message = str(info.value)
    assert "55.68" not in message
    assert "12.57" not in message


@pytest.mark.parametrize("failure", ["503", "timeout"])
async def test_failed_run_does_not_log_coordinates(
    failure: str, caplog: pytest.LogCaptureFixture
) -> None:
    lat, lon = 55.6812, 12.5734
    leaky_url = f"{URL}?latitude={lat}&longitude={lon}"
    source = WeatherSource(lat, lon, 15, 45)
    repo = MagicMock()
    clock = MagicMock()
    clock.now.return_value = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
    with respx.mock, caplog.at_level(logging.DEBUG):
        if failure == "503":
            respx.get(URL).respond(status_code=503)
        else:
            respx.get(URL).mock(side_effect=httpx.ReadTimeout("timed out: " + leaky_url))
        await run_source(source, repo, clock)

    assert "weather failed" in caplog.text  # the failure was logged ...
    assert str(lat) not in caplog.text  # ... without the coordinates
    assert str(lon) not in caplog.text


async def test_fetch_current_without_cloud_data_still_works() -> None:
    old = {"current": {k: v for k, v in GOOD["current"].items() if k != "cloud_cover"}}
    with respx.mock:
        respx.get(URL).respond(json=old)
        async with httpx.AsyncClient() as client:
            obs = await fetch_current(client, 55.68, 12.57)
    assert obs.cloud_cover_pct is None
    assert obs.cloud_hours == ()


async def test_source_stores_cloud_cover_in_the_record() -> None:
    with respx.mock:
        respx.get(URL).respond(json=GOOD)
        records = await WeatherSource(55.68, 12.57, 15, 45).fetch()
    assert records[0].payload["cloud_cover_pct"] == 35.0
    assert records[0].payload["cloud_hours"][0] == {
        "time": "2026-11-22T10:00:00+00:00",
        "pct": 35.0,
    }
