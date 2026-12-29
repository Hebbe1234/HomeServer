from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import respx

from homeserver import trips_weather as tw
from tests.helpers import FixedClock

TODAY = date(2027, 3, 1)


def test_split_days_marks_days_beyond_the_16_day_horizon() -> None:
    inside, beyond = tw.split_days(date(2027, 3, 14), date(2027, 3, 20), TODAY)
    assert inside == [date(2027, 3, 14), date(2027, 3, 15), date(2027, 3, 16)]
    assert beyond == [date(2027, 3, 17), date(2027, 3, 18), date(2027, 3, 19), date(2027, 3, 20)]


def test_split_days_skips_days_already_gone_and_handles_extremes() -> None:
    inside, beyond = tw.split_days(date(2027, 2, 27), date(2027, 3, 2), TODAY)
    assert inside == [date(2027, 3, 1), date(2027, 3, 2)] and beyond == []
    assert tw.split_days(date(2027, 2, 1), date(2027, 2, 5), TODAY) == ([], [])
    inside, beyond = tw.split_days(date(2027, 4, 1), date(2027, 4, 2), TODAY)
    assert inside == [] and len(beyond) == 2
    # day 16 (today + 15) is the last one inside
    assert tw.split_days(date(2027, 3, 16), date(2027, 3, 17), TODAY) == (
        [date(2027, 3, 16)],
        [date(2027, 3, 17)],
    )


GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"


@respx.mock
def test_geocode_hit_sends_only_the_name() -> None:
    route = respx.get(GEO).mock(
        return_value=httpx.Response(
            200, json={"results": [{"name": "Berlin", "latitude": 52.52, "longitude": 13.41}]}
        )
    )
    assert tw.geocode("Berlin") == (52.52, 13.41)
    assert dict(route.calls[0].request.url.params) == {
        "name": "Berlin",
        "count": "1",
        "format": "json",
    } | {"language": "en"}
    assert "HomeServer" in route.calls[0].request.headers["user-agent"]


@respx.mock
def test_geocode_empty_result_is_a_miss() -> None:
    respx.get(GEO).mock(return_value=httpx.Response(200, json={"generationtime_ms": 0.3}))
    assert tw.geocode("Nowhereville") is None


@respx.mock
def test_geocode_5xx_raises() -> None:
    respx.get(GEO).mock(return_value=httpx.Response(503))
    with pytest.raises(tw.GeocodeError):
        tw.geocode("Berlin")


DAILY = {
    "daily": {
        "time": ["2027-03-14", "2027-03-15"],
        "temperature_2m_min": [1.0, 2.5],
        "temperature_2m_max": [8.0, 9.5],
        "precipitation_sum": [0.0, 3.2],
        "weather_code": [3, 61],
    }
}


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    tw.CACHE.clear()


@respx.mock
def test_forecast_fetches_in_horizon_days_and_marks_the_rest() -> None:
    route = respx.get(FORECAST).mock(return_value=httpx.Response(200, json=DAILY))
    clock = FixedClock(datetime(2027, 3, 1, 12, tzinfo=UTC))
    days = tw.destination_forecast(52.52, 13.41, date(2027, 3, 14), date(2027, 3, 18), clock.now())
    assert [d.day for d in days] == [date(2027, 3, 14) + timedelta(i) for i in range(5)]
    assert days[0].available and days[0].temp_max == 8.0 and days[1].weather_code == 61
    assert not days[2].available and days[2].temp_min is None
    params = route.calls[0].request.url.params
    assert params["start_date"] == "2027-03-14" and params["end_date"] == "2027-03-16"
    assert params["latitude"] == "52.52" and "55." not in str(route.calls[0].request.url)


@respx.mock
def test_forecast_is_cached_for_three_hours() -> None:
    route = respx.get(FORECAST).mock(return_value=httpx.Response(200, json=DAILY))
    t0 = datetime(2027, 3, 1, 12, tzinfo=UTC)
    args = (52.52, 13.41, date(2027, 3, 14), date(2027, 3, 15))
    tw.destination_forecast(*args, t0)
    tw.destination_forecast(*args, t0 + timedelta(hours=2, minutes=59))
    assert route.call_count == 1
    tw.destination_forecast(*args, t0 + timedelta(hours=3, minutes=1))
    assert route.call_count == 2


@respx.mock
def test_forecast_5xx_raises_and_is_not_cached() -> None:
    route = respx.get(FORECAST).mock(return_value=httpx.Response(500))
    t0 = datetime(2027, 3, 1, 12, tzinfo=UTC)
    args = (52.52, 13.41, date(2027, 3, 14), date(2027, 3, 15))
    with pytest.raises(tw.ForecastError):
        tw.destination_forecast(*args, t0)
    with pytest.raises(tw.ForecastError):
        tw.destination_forecast(*args, t0)
    assert route.call_count == 2


def test_forecast_with_no_days_in_horizon_makes_no_request() -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(FORECAST)
        days = tw.destination_forecast(
            52.5, 13.4, date(2027, 6, 1), date(2027, 6, 2), datetime(2027, 3, 1, tzinfo=UTC)
        )
    assert route.call_count == 0 and [d.available for d in days] == [False, False]
