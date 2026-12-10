import random
from datetime import date, timedelta
from typing import Any

import pytest

from homeserver.meter import (
    MIN_HISTORY_DAYS,
    Baseline,
    HistoryDay,
    MeterForecast,
    forecast_month,
    heating_degrees,
    meter_line,
    month_cost,
    pick_baseline,
)

TODAY = date(2026, 3, 10)
BASE, SLOPE = 5.0, 0.8


def temp_for(d: date) -> float:
    return 6.0 + 5.0 * ((d.toordinal() * 7) % 11 - 5) / 5  # wiggles between 1 and 11 C


def history(
    last: date = TODAY - timedelta(days=1),
    n: int = 60,
    noise: float = 0.0,
    slope: float = SLOPE,
    seed: int = 1,
) -> list[HistoryDay]:
    rng = random.Random(seed)  # noqa: S311
    days = []
    for i in range(n):
        d = last - timedelta(days=n - 1 - i)
        t = temp_for(d)
        kwh = BASE + slope * heating_degrees(t) + rng.gauss(0, noise)
        days.append(HistoryDay(d, [kwh / 24] * 24, t))
    return days


def prices(first: date, last: date, value: float = 1.0) -> dict[date, float]:
    return {first + timedelta(days=i): value for i in range((last - first).days + 1)}


def run(**over: Any) -> MeterForecast:
    args: dict[str, Any] = {
        "history": history(),
        "today": TODAY,
        "forecast_temps": {},
        "normal_temps": {},
        "prices": prices(date(2026, 1, 1), date(2026, 3, 31)),
        "tariff_dkk_per_kwh": 0.5,
        "extra_dkk_per_kwh": 0.3,
    }
    args.update(over)
    return forecast_month(**args)


def test_heating_degrees_below_17_only() -> None:
    assert heating_degrees(10.0) == 7.0
    assert heating_degrees(17.0) == 0.0
    assert heating_degrees(25.0) == 0.0


def test_fit_recovers_a_known_slope() -> None:
    r = run()
    assert r.status == "ok"
    assert r.slope_kwh_per_degree == pytest.approx(SLOPE, abs=1e-6)
    assert r.base_kwh_per_day == pytest.approx(BASE, abs=1e-6)
    assert r.fit_r2 == pytest.approx(1.0, abs=1e-6)
    assert r.weak_fit is False


def test_fit_with_noise_is_close_and_the_range_is_wider() -> None:
    quiet, noisy = run(), run(history=history(noise=1.0, n=120))
    assert noisy.slope_kwh_per_degree == pytest.approx(SLOPE, abs=0.15)
    assert noisy.fit_r2 < 1.0
    assert noisy.high_dkk - noisy.low_dkk > quiet.high_dkk - quiet.low_dkk
    assert noisy.low_dkk < noisy.forecast_month_dkk < noisy.high_dkk


def test_weak_fit_is_flagged() -> None:
    r = run(history=history(slope=0.0, noise=2.0, n=90))
    assert r.status == "ok"
    assert r.fit_r2 < 0.3
    assert r.weak_fit is True


def test_data_to_is_the_last_day_with_data() -> None:
    assert run().data_to == TODAY - timedelta(days=1)
    assert run(history=history(last=TODAY - timedelta(days=3))).data_to == TODAY - timedelta(days=3)


def test_too_little_history_gives_insufficient_data() -> None:
    r = run(history=history(n=MIN_HISTORY_DAYS - 1))
    assert r.status == "insufficient_data"
    assert r.forecast_month_dkk is None and r.fit_r2 is None
    assert run(history=history(n=MIN_HISTORY_DAYS)).status == "ok"


def test_days_without_temperature_do_not_count_as_history() -> None:
    days = [HistoryDay(d.day, d.kwh, None) for d in history(n=40)[:20]] + history(n=40)[20:]
    assert run(history=days).status == "insufficient_data"


def test_month_to_date_actual_uses_price_plus_tariff() -> None:
    h = history()
    r = run(prices=prices(date(2026, 1, 1), date(2026, 3, 31), 1.0))
    mtd_kwh = sum(sum(d.kwh) for d in h if d.day.month == 3)
    assert r.month_to_date_kwh == pytest.approx(mtd_kwh)
    assert r.month_to_date_dkk == pytest.approx(mtd_kwh * 1.5)
    assert r.tariff_included is True


def test_missing_tariff_falls_back_to_the_setting_and_says_so() -> None:
    r = run(tariff_dkk_per_kwh=None, extra_dkk_per_kwh=0.3)
    assert r.tariff_included is False
    assert r.month_to_date_dkk == pytest.approx(r.month_to_date_kwh * 1.3)


def test_cold_week_raises_the_forecast() -> None:
    mild = {TODAY + timedelta(days=i): 12.0 for i in range(1, 8)}
    cold = {TODAY + timedelta(days=i): -3.0 for i in range(1, 8)}
    a, b = run(forecast_temps=mild), run(forecast_temps=cold)
    assert b.forecast_month_dkk > a.forecast_month_dkk
    assert b.next7_kwh[1][1] > a.next7_kwh[1][1]


def test_coming_cold_adds_cost_against_normal_temperatures() -> None:
    normals = {TODAY + timedelta(days=i): 8.0 for i in range(0, 25)}
    cold = {TODAY + timedelta(days=i): -2.0 for i in range(1, 4)}
    r = run(forecast_temps=cold, normal_temps=normals)
    # three days, 10 degrees colder, slope 0.8 kWh per degree, 1.5 DKK per kWh
    assert r.cold_adds_dkk == pytest.approx(3 * 10 * SLOPE * 1.5, rel=1e-6)
    assert run(forecast_temps=normals, normal_temps=normals).cold_adds_dkk == pytest.approx(0.0)


def test_next_seven_days_start_today() -> None:
    r = run()
    assert [d for d, _ in r.next7_kwh] == [TODAY + timedelta(days=i) for i in range(7)]


def test_forecast_for_remaining_days_without_any_temperature_uses_history_mean() -> None:
    r = run()
    assert r.status == "ok"
    assert r.forecast_month_dkk > r.month_to_date_dkk


def test_missing_prices_fall_back_to_the_14_day_mean() -> None:
    p = prices(date(2026, 2, 1), date(2026, 3, 5), 1.0)
    p.update(prices(date(2026, 3, 6), date(2026, 3, 8), 2.0))
    mean = sum(p[d] for d in sorted(p)[-14:]) / 14
    h = history()
    expected = sum(sum(d.kwh) * (p.get(d.day, mean) + 0.5) for d in h if d.day.month == 3)
    r = run(prices=p)
    assert r.status == "ok"
    assert r.month_to_date_dkk == pytest.approx(expected)


def test_no_prices_at_all_is_insufficient() -> None:
    r = run(prices={})
    assert r.status == "insufficient_data"
    assert r.reason == "no prices"


def test_month_boundary_forecasts_only_the_rest_of_the_month() -> None:
    last_day = date(2026, 3, 31)
    r = run(
        today=last_day,
        history=history(last=last_day - timedelta(days=1)),
        normal_temps={last_day: 5.0},
    )
    assert r.status == "ok"
    one_day = (BASE + SLOPE * heating_degrees(5.0)) * 1.5  # price 1.0 + tariff 0.5
    assert r.forecast_month_dkk - r.month_to_date_dkk == pytest.approx(one_day)
    # first of the month: nothing to date, the whole month is forecast
    first = date(2026, 4, 1)
    r2 = run(
        today=first,
        history=history(last=first - timedelta(days=1)),
        prices=prices(date(2026, 1, 1), date(2026, 4, 30)),
        normal_temps={first + timedelta(days=i): 5.0 for i in range(30)},
    )
    assert r2.month_to_date_kwh == 0.0
    assert r2.forecast_month_dkk == pytest.approx(30 * one_day)


def test_a_complete_month_has_no_remaining_days_and_a_zero_range() -> None:
    # history ends on the last day of the month, today is that same day
    last_day = date(2026, 3, 31)
    r = run(today=last_day, history=history(last=last_day))
    assert r.forecast_month_dkk == pytest.approx(r.month_to_date_dkk)
    assert r.low_dkk == r.high_dkk == r.forecast_month_dkk


def test_dst_days_with_23_and_25_hours_count_their_actual_kwh() -> None:
    days = history(last=date(2026, 3, 31), n=60)
    spring, fall = date(2026, 3, 29), date(2026, 3, 28)
    adjusted = []
    for d in days:
        if d.day == spring:
            d = HistoryDay(d.day, [sum(d.kwh) / 23] * 23, d.mean_temp)
        elif d.day == fall:
            d = HistoryDay(d.day, [sum(d.kwh) / 25] * 25, d.mean_temp)
        adjusted.append(d)
    r = run(today=date(2026, 3, 31), history=adjusted)
    # the daily totals are unchanged, so the fit is too
    assert r.slope_kwh_per_degree == pytest.approx(SLOPE, abs=1e-6)
    assert r.month_to_date_kwh == pytest.approx(sum(sum(d.kwh) for d in days if d.day.month == 3))


def flat_days(year: int, month: int, kwh: float, skip: int = 0) -> list[HistoryDay]:
    first = date(year, month, 1)
    n = 31 if month in (1, 3, 5, 7, 8, 10, 12) else 30
    return [HistoryDay(first + timedelta(days=i), [kwh / 24] * 24, 5.0) for i in range(n - skip)]


def ok_forecast(month: float, weak: bool = False, cold: float = 0.0) -> MeterForecast:
    return MeterForecast(
        "ok", weak_fit=weak, forecast_month_dkk=month, cold_adds_dkk=cold, fit_r2=0.9
    )


def test_month_cost_prices_the_days() -> None:
    days = flat_days(2025, 3, 10.0)
    cost = month_cost(days, 2025, 3, TODAY, prices(date(2026, 1, 1), TODAY, 1.0), 0.5, 0.0)
    assert cost == pytest.approx(31 * 10.0 * 1.5)


def test_month_cost_needs_nearly_the_whole_month() -> None:
    days = flat_days(2025, 3, 10.0, skip=5)
    assert month_cost(days, 2025, 3, TODAY, {TODAY: 1.0}, None, 0.0) is None
    assert month_cost([], 2025, 3, TODAY, {TODAY: 1.0}, None, 0.0) is None


def test_baseline_prefers_last_year_then_last_month() -> None:
    p = {TODAY: 1.0}
    both = flat_days(2025, 3, 10.0) + flat_days(2026, 2, 8.0)
    b = pick_baseline(both, TODAY, p, None, 0.0)
    assert b is not None and b.label == "last March"
    b = pick_baseline(flat_days(2026, 2, 8.0), TODAY, p, None, 0.0)
    assert b is not None and b.label == "last month"
    assert pick_baseline([], TODAY, p, None, 0.0) is None


def test_baseline_in_january_looks_at_december() -> None:
    b = pick_baseline(flat_days(2025, 12, 8.0), date(2026, 1, 15), {TODAY: 1.0}, None, 0.0)
    assert b is not None and b.label == "last month"


def test_line_shows_when_forecast_is_far_from_the_baseline() -> None:
    line = meter_line(ok_forecast(1243.0), Baseline("last January", 1150.0))
    assert line is None  # 8% is within the threshold
    line = meter_line(ok_forecast(1243.0), Baseline("last January", 1100.0))
    assert line == "Electricity: month ends about 1,240 kr, 140 kr over last January"


def test_line_says_under_for_a_cheaper_month() -> None:
    line = meter_line(ok_forecast(800.0), Baseline("last month", 1000.0))
    assert line == "Electricity: month ends about 800 kr, 200 kr under last month"


def test_line_hidden_for_weak_fit_missing_baseline_or_no_forecast() -> None:
    base = Baseline("last month", 1000.0)
    assert meter_line(ok_forecast(1500.0, weak=True), base) is None
    assert meter_line(ok_forecast(1500.0), None) is None
    assert meter_line(MeterForecast("insufficient_data", "no meter data"), base) is None


def test_line_mentions_a_cold_snap_above_five_percent() -> None:
    base = Baseline("last January", 1000.0)
    assert "cold snap" not in (meter_line(ok_forecast(1500.0, cold=70.0), base) or "")
    line = meter_line(ok_forecast(1500.0, cold=80.0), base)
    assert line is not None and line.endswith(", a cold snap adds about 80 kr")
