"""Loads the meter forecast inputs from stored records (meter days, weather, prices, charges)."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.meter import (
    NEXT_DAYS,
    Baseline,
    HistoryDay,
    MeterForecast,
    forecast_month,
    meter_line,
    pick_baseline,
)
from homeserver.normals import _forecast_means
from homeserver.store.repo import Repository

MIN_OBSERVED_HOURS = 20  # a day with fewer measured hours has no trustworthy mean temperature
NORMAL_WINDOW_DAYS = 3  # climate normal = mean of the same calendar day +/- this, every year
PRICE_LOOKBACK_DAYS = 62


@dataclass(frozen=True)
class MeterReport:
    forecast: MeterForecast
    baseline: Baseline | None
    line: str | None


def _hour_temps(repo: Repository, tz: ZoneInfo, now: datetime) -> dict[date, list[float]]:
    """Temperatures per local day: measured (ERA5) hours, else the hours of stored forecasts."""
    hours: dict[str, float] = {}
    for r in repo.list_records("weather_forecast", "forecast_snapshot", now - timedelta(days=800)):
        if r.payload.get("model") == "best_match":
            _collect(hours, r.payload.get("hours", []))
    for r in repo.list_records("weather_forecast", "observed_hours"):
        _collect(hours, r.payload.get("hours", []))
    by_day: dict[date, list[float]] = {}
    for stamp, temp in hours.items():
        at = datetime.fromisoformat(stamp).replace(tzinfo=UTC).astimezone(tz)
        by_day.setdefault(at.date(), []).append(temp)
    return by_day


def _collect(into: dict[str, float], rows: Any) -> None:
    for row in rows:
        try:
            into[str(row["time"])] = float(row["temp_c"])
        except (KeyError, TypeError, ValueError):
            continue


def _daily_prices(repo: Repository, tz: ZoneInfo, now: datetime) -> dict[date, float]:
    buckets: dict[date, list[float]] = {}
    for r in repo.list_records(
        "electricity", "spot_price", now - timedelta(days=PRICE_LOOKBACK_DAYS)
    ):
        buckets.setdefault(r.observed_at.astimezone(tz).date(), []).append(
            float(r.payload["dkk_per_kwh"])
        )
    return {d: sum(v) / len(v) for d, v in buckets.items()}


def _tariff(repo: Repository) -> float | None:
    """All-in DKK per kWh from the stored charges: mean of each tariff plus the per-kWh fees;
    None when no tariff is known (subscriptions are fixed and not part of it)."""
    r = repo.latest_record("meter", "meter_charges")
    if r is None:
        return None
    tariffs = [t.get("hourly") or [] for t in r.payload.get("tariffs", [])]
    tariffs = [t for t in tariffs if t]
    if not tariffs:
        return None
    total = sum(sum(t) / len(t) for t in tariffs)
    return float(total + sum(float(f.get("dkk", 0.0)) for f in r.payload.get("fees", [])))


def _normals(repo: Repository, days: list[date]) -> dict[date, float]:
    if repo.climate_coverage() is None or not days:
        return {}
    climate = [
        (d, t)
        for d, t, _ in repo.list_climate_days(date(1900, 1, 1), date(2100, 1, 1))
        if t is not None
    ]
    out: dict[date, float] = {}
    for day in days:
        temps = [
            t
            for d, t in climate
            if d.year != day.year
            and abs(
                (
                    d.replace(year=2001, day=min(d.day, 28))
                    - day.replace(year=2001, day=min(day.day, 28))
                ).days
            )
            <= NORMAL_WINDOW_DAYS
        ]
        if temps:
            out[day] = sum(temps) / len(temps)
    return out


def get_meter(repo: Repository, settings: Settings, clock: Clock) -> MeterReport:
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    temps = _hour_temps(repo, tz, now)
    history = []
    for r in repo.list_records("meter", "meter_day"):
        kwh = [float(v) for v in r.payload.get("kwh", [])]
        day = date.fromisoformat(str(r.payload["day"]))
        t = temps.get(day, [])
        history.append(
            HistoryDay(day, kwh, sum(t) / len(t) if len(t) >= MIN_OBSERVED_HOURS else None)
        )
    prices = _daily_prices(repo, tz, now)
    tariff = _tariff(repo)
    month_end = date(today.year + today.month // 12, today.month % 12 + 1, 1)
    horizon = [today + timedelta(days=i) for i in range(max(NEXT_DAYS, (month_end - today).days))]
    forecast = forecast_month(
        history,
        today,
        _forecast_means(repo, now, tz),
        _normals(repo, horizon),
        prices,
        tariff,
        settings.meter_extra_dkk_per_kwh,
    )
    baseline = (
        pick_baseline(history, today, prices, tariff, settings.meter_extra_dkk_per_kwh)
        if forecast.status == "ok"
        else None
    )
    return MeterReport(forecast, baseline, meter_line(forecast, baseline))
