import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 10.0
CLOUD_HOURS = 48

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
    cloud_cover_pct: float | None = None  # current cloud cover, when Open-Meteo gave it
    # Hourly cloud cover (hour start as UTC ISO text, percent) for the next two days.
    cloud_hours: tuple[tuple[str, float], ...] = ()


async def fetch_current(client: httpx.AsyncClient, lat: float, lon: float) -> WeatherObservation:
    params: dict[str, str | float | int] = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,weather_code,wind_speed_10m,cloud_cover",
        "hourly": "cloud_cover",
        "forecast_hours": CLOUD_HOURS,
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
        cloud = current.get("cloud_cover")
        return WeatherObservation(
            observed_at=observed_at,
            temperature_c=float(current["temperature_2m"]),
            wind_kmh=float(current["wind_speed_10m"]),
            weather_code=int(current["weather_code"]),
            cloud_cover_pct=None if cloud is None else float(cloud),
            cloud_hours=_parse_cloud_hours(body),
        )
    except (TypeError, ValueError) as exc:
        raise WeatherFetchError(f"open-meteo response has malformed fields: {exc}") from exc


def _parse_cloud_hours(body: object) -> tuple[tuple[str, float], ...]:
    """Hourly cloud cover; old or partial responses give an empty tuple (it is optional)."""
    hourly = body.get("hourly") if isinstance(body, dict) else None
    if not isinstance(hourly, dict):
        return ()
    times, values = hourly.get("time"), hourly.get("cloud_cover")
    if not isinstance(times, list) or not isinstance(values, list):
        return ()
    rows: list[tuple[str, float]] = []
    for t, v in zip(times, values, strict=False):
        if v is None:
            continue
        try:
            moment = datetime.fromisoformat(str(t)).replace(tzinfo=UTC)
            rows.append((moment.isoformat(), float(v)))
        except ValueError:
            continue
    return tuple(rows)
