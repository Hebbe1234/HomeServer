from datetime import date
from typing import Any

import httpx
import pytest
import respx
from pydantic import ValidationError

from homeserver.core.config import Settings
from homeserver.sources.climate.client import (
    ARCHIVE_URL,
    ClimateFetchError,
    fetch_daily,
    parse_base_years,
)

BODY: dict[str, Any] = {
    "daily": {
        "time": ["1991-01-01", "1991-01-02", "1991-01-03"],
        "temperature_2m_mean": [1.5, None, -2.0],
        "precipitation_sum": [0.2, None, 4.5],
    }
}


async def test_fetch_daily_parses_one_request() -> None:
    with respx.mock:
        route = respx.get(ARCHIVE_URL).respond(json=BODY)
        async with httpx.AsyncClient() as client:
            days = await fetch_daily(client, 57.05, 9.92, "Europe/Copenhagen", 1991, 2020)
    assert route.call_count == 1
    params = route.calls.last.request.url.params
    assert params["start_date"] == "1991-01-01"
    assert params["end_date"] == "2020-12-31"
    assert params["daily"] == "temperature_2m_mean,precipitation_sum"
    assert params["timezone"] == "Europe/Copenhagen"
    # The day with no values at all is dropped.
    assert [(d.day, d.temp_mean, d.precip_sum) for d in days] == [
        (date(1991, 1, 1), 1.5, 0.2),
        (date(1991, 1, 3), -2.0, 4.5),
    ]


async def test_http_error_hides_the_coordinates() -> None:
    with respx.mock:
        respx.get(ARCHIVE_URL).mock(side_effect=httpx.ConnectError("boom 57.05 9.92"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(ClimateFetchError) as err:
                await fetch_daily(client, 57.05, 9.92, "UTC", 1991, 2020)
    assert "57.05" not in str(err.value) and "9.92" not in str(err.value)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"daily": {"time": []}},
        {"daily": {"time": [], "temperature_2m_mean": [], "precipitation_sum": []}},
    ],
)
async def test_unusable_bodies_raise(body: dict[str, Any]) -> None:
    with respx.mock:
        respx.get(ARCHIVE_URL).respond(json=body)
        async with httpx.AsyncClient() as client:
            with pytest.raises(ClimateFetchError):
                await fetch_daily(client, 1.0, 2.0, "UTC", 1991, 2020)


def test_parse_base_years() -> None:
    assert parse_base_years("1991-2020") == (1991, 2020)
    assert parse_base_years(" 2000 - 2010 ") == (2000, 2010)


@pytest.mark.parametrize(
    "bad", ["", "1991", "1991-20", "2020-1991", "1900-1950", "1991-2999", "abc"]
)
def test_malformed_base_years_are_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_base_years(bad)


def test_settings_default_and_validation() -> None:
    kw: dict[str, Any] = {"database_url": "postgresql://u@h/db", "home_lat": 57.0, "home_lon": 9.9}
    assert Settings(**kw).climate_base_years == "1991-2020"
    with pytest.raises(ValidationError):
        Settings(**kw, climate_base_years="nonsense")
