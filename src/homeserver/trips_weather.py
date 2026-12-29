"""Destination coordinates and weather for the trip planner, both from Open-Meteo.

Only the destination name and the destination coordinates are ever sent: never the home
coordinates. Polite by design: one geocoding request when a trip is created or its destination
changes, a generic User-Agent, and forecasts cached in memory for three hours.
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import httpx

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "HomeServerBot/1.0 (personal hub)"
TIMEOUT_SECONDS = 10.0
HORIZON_DAYS = 16  # Open-Meteo's daily forecast reaches today + 15
CACHE_TTL = timedelta(hours=3)

# httpx logs every request URL at INFO; keep the coordinates out of the logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class GeocodeError(Exception):
    """The geocoder could not be reached or returned an unusable response (not a miss)."""


class ForecastError(Exception):
    """The forecast could not be fetched or parsed."""


@dataclass(frozen=True)
class TripDay:
    day: date
    available: bool  # False for days beyond the forecast horizon ("not yet available")
    temp_min: float | None = None
    temp_max: float | None = None
    precipitation_mm: float | None = None
    weather_code: int | None = None


def geocode(name: str, client: httpx.Client | None = None) -> tuple[float, float] | None:
    """Coordinates of the best match for `name`; None when the geocoder has no match."""
    params = {"name": name, "count": "1", "language": "en", "format": "json"}
    try:
        if client is None:
            with httpx.Client(timeout=TIMEOUT_SECONDS) as own:
                response = own.get(GEOCODING_URL, params=params, headers={"User-Agent": USER_AGENT})
        else:
            response = client.get(GEOCODING_URL, params=params, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise GeocodeError(f"geocoding failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise GeocodeError(f"geocoding failed: {type(exc).__name__}") from None
    except ValueError:
        raise GeocodeError("geocoding returned a non-JSON body") from None
    if not isinstance(body, dict):
        raise GeocodeError("geocoding returned an unexpected body")
    results = body.get("results")
    if not results:
        return None
    try:
        return float(results[0]["latitude"]), float(results[0]["longitude"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise GeocodeError("geocoding result has no usable coordinates") from None


def split_days(start: date, end: date, today: date) -> tuple[list[date], list[date]]:
    """Trip days (today onwards) inside and beyond the forecast horizon."""
    last = today + timedelta(days=HORIZON_DAYS - 1)
    inside: list[date] = []
    beyond: list[date] = []
    day = max(start, today)
    while day <= end:
        (inside if day <= last else beyond).append(day)
        day += timedelta(days=1)
    return inside, beyond


class ForecastCache:
    def __init__(self) -> None:
        self._items: dict[tuple[float, float, date, date], tuple[datetime, list[TripDay]]] = {}

    def get(self, key: tuple[float, float, date, date], now: datetime) -> list[TripDay] | None:
        hit = self._items.get(key)
        if hit is None or now - hit[0] >= CACHE_TTL or now < hit[0]:
            return None
        return hit[1]

    def put(self, key: tuple[float, float, date, date], now: datetime, days: list[TripDay]) -> None:
        self._items[key] = (now, days)

    def clear(self) -> None:
        self._items.clear()


CACHE = ForecastCache()


def _fetch(lat: float, lon: float, first: date, last: date) -> list[TripDay]:
    params: dict[str, str | float] = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_min,temperature_2m_max,precipitation_sum,weather_code",
        "start_date": first.isoformat(),
        "end_date": last.isoformat(),
        "timezone": "auto",
    }
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            response = client.get(FORECAST_URL, params=params, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise ForecastError(f"forecast failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise ForecastError(f"forecast failed: {type(exc).__name__}") from None
    except ValueError:
        raise ForecastError("forecast returned a non-JSON body") from None
    return _parse(body)


def _parse(body: Any) -> list[TripDay]:
    daily = body.get("daily") if isinstance(body, dict) else None
    if not isinstance(daily, dict) or not isinstance(daily.get("time"), list):
        raise ForecastError("forecast response has no daily block")

    def column(name: str, i: int) -> Any:
        values = daily.get(name)
        return values[i] if isinstance(values, list) and i < len(values) else None

    try:
        return [
            TripDay(
                day=date.fromisoformat(str(day)),
                available=True,
                temp_min=column("temperature_2m_min", i),
                temp_max=column("temperature_2m_max", i),
                precipitation_mm=column("precipitation_sum", i),
                weather_code=column("weather_code", i),
            )
            for i, day in enumerate(daily["time"])
        ]
    except ValueError:
        raise ForecastError("forecast response has a bad date") from None


def destination_forecast(
    lat: float, lon: float, start: date, end: date, now: datetime
) -> list[TripDay]:
    """One entry per remaining trip day; days beyond the 16-day horizon are not available."""
    today = now.date()
    inside, beyond = split_days(start, end, today)
    days: list[TripDay] = []
    if inside:
        key = (lat, lon, inside[0], inside[-1])
        fetched = CACHE.get(key, now)
        if fetched is None:
            fetched = _fetch(lat, lon, inside[0], inside[-1])
            CACHE.put(key, now, fetched)
        by_day = {d.day: d for d in fetched}
        days.extend(by_day.get(day, TripDay(day=day, available=False)) for day in inside)
    days.extend(TripDay(day=day, available=False) for day in beyond)
    return days
