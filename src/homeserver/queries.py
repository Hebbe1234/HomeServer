from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository


@dataclass(frozen=True)
class WeatherResult:
    temperature_c: float
    wind_kmh: float
    weather_code: int
    as_of: datetime  # observation time, timezone-aware UTC
    stale: bool


def get_current_weather(repo: Repository, settings: Settings, clock: Clock) -> WeatherResult | None:
    """Latest stored observation, or None if there is none yet.

    Old data is still returned when fetches fail; it is just marked stale.
    """
    record = repo.latest_record("weather", "current")
    if record is None:
        return None
    observed_at = record.observed_at.astimezone(UTC)  # whatever the DB session timezone is
    max_age = timedelta(minutes=settings.weather_max_age_minutes)
    return WeatherResult(
        temperature_c=record.payload["temperature_c"],
        wind_kmh=record.payload["wind_kmh"],
        weather_code=record.payload["weather_code"],
        as_of=observed_at,
        stale=clock.now() - observed_at > max_age,
    )
