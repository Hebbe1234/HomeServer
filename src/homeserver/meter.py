"""Electricity bill forecast from the smart meter: daily kWh against outdoor temperature.

Pure: everything comes in as arguments. The model is daily kWh = base + slope x heating degrees,
where heating degrees = max(0, 17 C - mean temperature), fitted by least squares on the history.
The rest of the month is priced with forecast temperatures (climate normals beyond the forecast
horizon), spot prices (stored, else the mean of the 14 latest) plus tariff and fees. Prices are
daily means, so the bill is an estimate, not the invoice.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

BASE_TEMP_C = 17.0
MIN_HISTORY_DAYS = 30
WEAK_FIT_R2 = 0.3
PRICE_FALLBACK_DAYS = 14
RANGE_Z = 1.28  # the low/high range is an 80% band of the summed daily residuals
NEXT_DAYS = 7


def heating_degrees(temp_c: float) -> float:
    return max(0.0, BASE_TEMP_C - temp_c)


@dataclass(frozen=True)
class HistoryDay:
    day: date
    kwh: list[float]  # hourly values: 23 or 25 on DST days, the daily total is their sum
    mean_temp: float | None  # None: no temperature for the day, it is left out of the fit


@dataclass(frozen=True)
class MeterForecast:
    status: str  # "ok" or "insufficient_data"
    reason: str | None = None
    data_to: date | None = None  # last day with meter data
    fit_r2: float | None = None
    weak_fit: bool | None = None
    tariff_included: bool | None = None  # False: the extra DKK/kWh setting stood in for tariffs
    base_kwh_per_day: float | None = None
    slope_kwh_per_degree: float | None = None
    month_to_date_kwh: float | None = None
    month_to_date_dkk: float | None = None
    forecast_month_dkk: float | None = None
    low_dkk: float | None = None
    high_dkk: float | None = None
    next7_kwh: list[tuple[date, float]] | None = None
    cold_adds_dkk: float | None = None


def _insufficient(reason: str, data_to: date | None = None) -> MeterForecast:
    return MeterForecast("insufficient_data", reason, data_to=data_to)


def _fit(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    """(base, slope, r2, residual std) of kWh against heating degrees; slope never negative."""
    n = len(points)
    mean_x = sum(x for x, _ in points) / n
    mean_y = sum(y for _, y in points) / n
    var_x = sum((x - mean_x) ** 2 for x, _ in points)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / var_x if var_x > 0 else 0.0
    if slope < 0:
        slope = 0.0
    base = mean_y - slope * mean_x
    ss_tot = sum((y - mean_y) ** 2 for _, y in points)
    ss_res = sum((y - (base + slope * x)) ** 2 for x, y in points)
    r2 = max(0.0, 1.0 - ss_res / ss_tot) if ss_tot > 0 else 0.0
    sigma = math.sqrt(ss_res / (n - 2)) if n > 2 else 0.0
    return base, slope, r2, sigma


def forecast_month(
    history: list[HistoryDay],
    today: date,
    forecast_temps: Mapping[date, float],
    normal_temps: Mapping[date, float],
    prices: Mapping[date, float],
    tariff_dkk_per_kwh: float | None,
    extra_dkk_per_kwh: float,
) -> MeterForecast:
    """Month-to-date and end-of-month cost for the month of `today`.

    `prices` and the tariff are DKK per kWh (daily mean spot price; the tariff and fees as one
    all-in number). Without a tariff `extra_dkk_per_kwh` is added instead and `tariff_included`
    is False.
    """
    days = sorted((d for d in history if d.kwh), key=lambda d: d.day)
    if not days:
        return _insufficient("no meter data")
    data_to = days[-1].day
    usable = [d for d in days if d.mean_temp is not None]
    if len(usable) < MIN_HISTORY_DAYS:
        return _insufficient(f"{len(usable)} days of history, {MIN_HISTORY_DAYS} needed", data_to)
    if not prices:
        return _insufficient("no prices", data_to)

    base, slope, r2, sigma = _fit(
        [(heating_degrees(d.mean_temp or 0.0), sum(d.kwh)) for d in usable]
    )
    mean_temp = sum(d.mean_temp or 0.0 for d in usable) / len(usable)
    stored = sorted(d for d in prices if d <= today) or sorted(prices)
    fallback_price = sum(prices[d] for d in stored[-PRICE_FALLBACK_DAYS:]) / len(
        stored[-PRICE_FALLBACK_DAYS:]
    )
    tariff_included = tariff_dkk_per_kwh is not None
    add_on = tariff_dkk_per_kwh if tariff_dkk_per_kwh is not None else extra_dkk_per_kwh

    def rate(day: date) -> float:
        return prices.get(day, fallback_price) + add_on

    def predicted_kwh(temp_c: float) -> float:
        return base + slope * heating_degrees(temp_c)

    def temp(day: date) -> float:
        if day in forecast_temps:
            return forecast_temps[day]
        return normal_temps.get(day, mean_temp)

    in_month = [d for d in days if (d.day.year, d.day.month) == (today.year, today.month)]
    in_month = [d for d in in_month if d.day <= today]
    mtd_kwh = sum(sum(d.kwh) for d in in_month)
    mtd_dkk = sum(sum(d.kwh) * rate(d.day) for d in in_month)

    next_month = date(today.year + today.month // 12, today.month % 12 + 1, 1)
    first_open = max(today.replace(day=1), data_to + timedelta(days=1))
    remaining = [first_open + timedelta(days=i) for i in range((next_month - first_open).days)]
    rest_dkk = sum(predicted_kwh(temp(d)) * rate(d) for d in remaining)
    avg_rate = sum(rate(d) for d in remaining) / len(remaining) if remaining else 0.0
    spread = RANGE_Z * sigma * math.sqrt(len(remaining)) * avg_rate
    forecast = mtd_dkk + rest_dkk

    # "Coming cold": the days that have a forecast temperature, priced against normal weather.
    cold_adds = sum(
        (predicted_kwh(forecast_temps[d]) - predicted_kwh(normal_temps[d])) * rate(d)
        for d in remaining
        if d in forecast_temps and d in normal_temps
    )
    next7 = [
        (d, predicted_kwh(temp(d))) for d in (today + timedelta(days=i) for i in range(NEXT_DAYS))
    ]
    return MeterForecast(
        status="ok",
        data_to=data_to,
        fit_r2=r2,
        weak_fit=r2 < WEAK_FIT_R2,
        tariff_included=tariff_included,
        base_kwh_per_day=base,
        slope_kwh_per_degree=slope,
        month_to_date_kwh=mtd_kwh,
        month_to_date_dkk=mtd_dkk,
        forecast_month_dkk=forecast,
        low_dkk=max(mtd_dkk, forecast - spread),
        high_dkk=forecast + spread,
        next7_kwh=next7,
        cold_adds_dkk=cold_adds,
    )
