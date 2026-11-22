import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 10.0

# httpx logs every request URL at INFO, and ours carries the home coordinates.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class WeatherFetchError(Exception):
    """Open-Meteo could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class WeatherObservation:
    observed_at: datetime  # timezone-aware UTC
    temperature_c: float
    wind_kmh: float
    weather_code: int


async def fetch_current(client: httpx.AsyncClient, lat: float, lon: float) -> WeatherObservation:
    params: dict[str, str | float] = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,weather_code,wind_speed_10m",
        "timezone": "UTC",
    }
    try:
        response = await client.get(OPEN_METEO_URL, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPError as exc:
        raise WeatherFetchError(_describe(exc, lat, lon)) from None  # chained text has the URL
    except ValueError as exc:
        raise WeatherFetchError("open-meteo returned a non-JSON body") from exc
    return _parse(body)


def _describe(exc: httpx.HTTPError, lat: float, lon: float) -> str:
    """Error text for status/logs; must not contain the home coordinates (or request URL)."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"open-meteo request failed: HTTP {exc.response.status_code}"
    detail = str(exc)
    for secret in (str(lat), str(lon)):
        detail = detail.replace(secret, "<redacted>")
    return f"open-meteo request failed: {type(exc).__name__}: {detail}"


def _parse(body: object) -> WeatherObservation:
    current = body.get("current") if isinstance(body, dict) else None
    if not isinstance(current, dict):
        raise WeatherFetchError("open-meteo response has no 'current' object")
    missing = [
        key
        for key in ("time", "temperature_2m", "weather_code", "wind_speed_10m")
        if current.get(key) is None
    ]
    if missing:
        raise WeatherFetchError(f"open-meteo response missing fields: {', '.join(missing)}")
    try:
        # Requested with timezone=UTC, so the naive ISO time is UTC.
        observed_at = datetime.fromisoformat(current["time"]).replace(tzinfo=UTC)
        return WeatherObservation(
            observed_at=observed_at,
            temperature_c=float(current["temperature_2m"]),
            wind_kmh=float(current["wind_speed_10m"]),
            weather_code=int(current["weather_code"]),
        )
    except (TypeError, ValueError) as exc:
        raise WeatherFetchError(f"open-meteo response has malformed fields: {exc}") from exc
