from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.fjord import month_stats, percentile, surge_rule

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
TZ = ZoneInfo("Europe/Copenhagen")


def _history(days: int, step_hours: int = 6) -> list[tuple[datetime, float]]:
    """Levels 0..99 cycling, spanning `days` days before T0."""
    n = days * 24 // step_hours
    return [(T0 - timedelta(hours=step_hours * (n - i)), float(i % 100)) for i in range(n)]


def test_percentile_interpolates() -> None:
    assert percentile([0.0, 10.0], 50) == 5.0
    assert percentile([5.0], 98) == 5.0
    assert percentile([float(i) for i in range(101)], 98) == 98.0


def test_thin_history_uses_the_fixed_limit() -> None:
    history = _history(10)
    below = surge_rule((T0, 99.0), history, 100.0)
    at = surge_rule((T0, 100.0), history, 100.0)
    above = surge_rule((T0, 130.0), history, 100.0)
    assert (below.unusual, below.basis, below.threshold) == (False, "limit", 100.0)
    assert at.unusual and above.unusual


def test_no_history_uses_the_fixed_limit() -> None:
    assert surge_rule((T0, 120.0), [], 100.0).unusual is True
    assert surge_rule((T0, 20.0), [], 100.0).unusual is False


def test_thirty_days_switch_to_the_percentile() -> None:
    history = _history(30)
    just_short = surge_rule((T0, 50.0), _history(29), 100.0)
    assert just_short.basis == "limit"
    s = surge_rule((T0, 50.0), history, 100.0)
    assert s.basis == "percentile"
    assert 96 <= s.threshold <= 99
    assert s.unusual is False  # 50 cm is under the limit and under p98
    assert surge_rule((T0, 99.0), history, 100.0).unusual is True  # over p98, under the limit


def test_percentile_basis_ignores_the_fixed_limit() -> None:
    quiet = [(T0 - timedelta(hours=6 * (200 - i)), 10.0 + i % 5) for i in range(200)]
    s = surge_rule((T0, 40.0), quiet, 100.0)
    assert s.basis == "percentile" and s.unusual is True


def test_latest_value_is_not_its_own_baseline() -> None:
    history = [*_history(30), (T0, 500.0)]
    assert surge_rule((T0, 500.0), history, 100.0).threshold < 100.0


def test_month_stats_uses_the_local_month_and_ignores_others() -> None:
    levels = [
        (datetime(2026, 10, 31, 22, 30, tzinfo=UTC), 90.0),  # 23:30 local, October
        (datetime(2026, 10, 31, 23, 30, tzinfo=UTC), 55.0),  # 00:30 local, November
        (datetime(2026, 11, 10, 12, 0, tzinfo=UTC), -40.0),
        (datetime(2026, 11, 20, 12, 0, tzinfo=UTC), 70.0),
        (datetime(2026, 12, 1, 12, 0, tzinfo=UTC), 300.0),
    ]
    temps = [(datetime(2026, 11, 5, tzinfo=UTC), 6.0), (datetime(2026, 11, 6, tzinfo=UTC), 7.0)]
    stats = month_stats(levels, temps, 2026, 11, TZ)
    assert stats is not None
    assert (stats.high_cm, stats.low_cm, stats.mean_water_temperature_c) == (70.0, -40.0, 6.5)
    assert month_stats(levels, temps, 2026, 9, TZ) is None


def test_month_stats_without_temperature() -> None:
    stats = month_stats([(datetime(2026, 11, 5, tzinfo=UTC), 10.0)], [], 2026, 11, TZ)
    assert stats is not None and stats.mean_water_temperature_c is None
