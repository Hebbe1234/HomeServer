"""Daily per-model snapshots of the hourly forecast (forecast report card input).

`hours` holds the next 48 h. The hours after that, up to 120 h, are kept apart in `later_hours`:
they are less certain, and most readers expect `hours` to end after two days.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from homeserver.sources.base import Record
from homeserver.sources.weather.client import OPEN_METEO_URL, TIMEOUT_SECONDS, _describe

# "best_match" is Open-Meteo's default blend, requested without a `models` parameter.
MODELS = ("best_match", "dmi_seamless", "ecmwf_ifs025")
HOURS = 48
TOTAL_HOURS = 120  # from a Wednesday snapshot this still reaches the end of Sunday
HOURLY = "temperature_2m,precipitation,wind_speed_10m"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
# ERA5 lags a few days; re-fetching a rolling window each run fills gaps after a missed run.
OBSERVATION_LAG_DAYS = 3
OBSERVATION_WINDOW_DAYS = 10


class ForecastFetchError(Exception):
    """A model's forecast could not be fetched or parsed."""


async def fetch_model_forecast(
    client: httpx.AsyncClient, lat: float, lon: float, model: str, now: datetime
) -> dict[str, Any]:
    params: dict[str, str | float | int] = {
        "latitude": lat,
        "longitude": lon,
        "hourly": HOURLY,
        "forecast_days": 6,
        "timezone": "UTC",
    }
    if model != "best_match":
        params["models"] = model
    try:
        response = await client.get(OPEN_METEO_URL, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPError as exc:
        raise ForecastFetchError(_describe(exc, lat, lon)) from None
    except ValueError as exc:
        raise ForecastFetchError("open-meteo returned a non-JSON body") from exc
    rows = _parse_hours(body, now)
    return {"model": model, "hours": rows[:HOURS], "later_hours": rows[HOURS:]}


async def fetch_observations(
    client: httpx.AsyncClient, lat: float, lon: float, now: datetime
) -> list[Record]:
    """Measured (ERA5) hourly values for days at least 3 days old, one record per day."""
    today = now.astimezone(UTC).date()
    end = today - timedelta(days=OBSERVATION_LAG_DAYS)
    start = end - timedelta(days=OBSERVATION_WINDOW_DAYS - 1)
    params: dict[str, str | float | int] = {
        "latitude": lat,
        "longitude": lon,
        "hourly": HOURLY,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": "UTC",
    }
    try:
        response = await client.get(ARCHIVE_URL, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPError as exc:
        raise ForecastFetchError(_describe(exc, lat, lon)) from None
    except ValueError as exc:
        raise ForecastFetchError("open-meteo archive returned a non-JSON body") from exc
    hourly = body.get("hourly") if isinstance(body, dict) else None
    if not isinstance(hourly, dict):
        raise ForecastFetchError("open-meteo archive response has no 'hourly' object")
    names = (
        ("temp_c", "temperature_2m"),
        ("precip_mm", "precipitation"),
        ("wind_kmh", "wind_speed_10m"),
    )
    times = hourly.get("time")
    series: dict[str, Any] = {key: hourly.get(name) for key, name in names}
    if not isinstance(times, list) or not all(isinstance(v, list) for v in series.values()):
        raise ForecastFetchError("open-meteo archive response has incomplete hourly series")
    by_day: dict[str, list[dict[str, Any]]] = {}
    try:
        for i, t in enumerate(times):
            row = {"time": t, **{key: series[key][i] for key in series}}
            if any(row[key] is None for key in series):
                continue  # not available yet
            by_day.setdefault(str(t)[:10], []).append(row)
    except (TypeError, IndexError) as exc:
        raise ForecastFetchError(f"open-meteo archive has malformed hourly data: {exc}") from exc
    return [
        Record(
            source="weather_forecast",
            kind="observed_hours",
            external_id=day,
            payload={"day": day, "hours": rows},
            observed_at=datetime.fromisoformat(day).replace(tzinfo=UTC),
        )
        for day, rows in by_day.items()
    ]


def _parse_hours(body: object, now: datetime) -> list[dict[str, Any]]:
    hourly = body.get("hourly") if isinstance(body, dict) else None
    if not isinstance(hourly, dict):
        raise ForecastFetchError("open-meteo response has no 'hourly' object")
    series: dict[str, Any] = {
        key: hourly.get(name)
        for key, name in (
            ("time", "time"),
            ("temp_c", "temperature_2m"),
            ("precip_mm", "precipitation"),
            ("wind_kmh", "wind_speed_10m"),
        )
    }
    if not all(isinstance(v, list) for v in series.values()):
        raise ForecastFetchError("open-meteo response has incomplete hourly series")
    start = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0, tzinfo=None)
    rows: list[dict[str, Any]] = []
    try:
        for i, t in enumerate(series["time"]):
            if datetime.fromisoformat(t) < start:
                continue
            rows.append(
                {
                    "time": t,
                    "temp_c": series["temp_c"][i],
                    "precip_mm": series["precip_mm"][i],
                    "wind_kmh": series["wind_kmh"][i],
                }
            )
            if len(rows) == TOTAL_HOURS:
                break
    except (TypeError, ValueError, IndexError) as exc:
        raise ForecastFetchError(f"open-meteo response has malformed hourly data: {exc}") from exc
    if not rows:
        raise ForecastFetchError("open-meteo response has no forecast hours")
    return rows


class WeatherForecastSource:
    name = "weather_forecast"

    def __init__(
        self,
        lat: float,
        lon: float,
        interval_minutes: int,
        max_age_minutes: int,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._lat = lat
        self._lon = lon
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._clock = clock or (lambda: datetime.now(UTC))
        self.partial_error: str | None = None

    async def fetch(self) -> list[Record]:
        now = self._clock()
        day = now.date().isoformat()
        records: list[Record] = []
        failures: list[str] = []
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            for model in MODELS:
                try:
                    snapshot = await fetch_model_forecast(client, self._lat, self._lon, model, now)
                except ForecastFetchError as exc:
                    failures.append(f"{model}: {exc}")
                    continue
                # One record per model per UTC day: a re-run the same day overwrites it.
                records.append(
                    Record(
                        source=self.name,
                        kind="forecast_snapshot",
                        external_id=f"{model}-{day}",
                        payload={"day": day, **snapshot},
                        observed_at=now,
                    )
                )
            # Verification input: what was measured. Not essential, so only reported on failure.
            try:
                observed = await fetch_observations(client, self._lat, self._lon, now)
            except ForecastFetchError as exc:
                failures.append(f"observations: {exc}")
                observed = []
        if not records:
            raise ForecastFetchError("; ".join(failures))
        records.extend(observed)
        self.partial_error = "; ".join(failures) if failures else None
        return records
