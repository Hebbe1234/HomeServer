from datetime import date, timedelta

import pytest

from homeserver.field_fill import evaluate_fill

TODAY = date(2026, 12, 4)


def _history(
    rates: list[float], total: int = 100, end: date = TODAY - timedelta(days=1)
) -> list[tuple[date, int, int]]:
    """Oldest-first rates ending on `end`, as (day, filled, total)."""
    n = len(rates)
    return [(end - timedelta(days=n - 1 - i), round(r * total), total) for i, r in enumerate(rates)]


@pytest.mark.parametrize(
    ("rates", "status", "run"),
    [
        ([0.9] * 14 + [0.2, 0.2, 0.2], "degraded", 3),
        ([0.9] * 15 + [0.2, 0.2, 0.9], "ok", 0),
        ([0.9] * 15 + [0.2, 0.9, 0.2], "ok", 1),
        ([0.9] * 15 + [0.2, 0.2], "ok", 2),
        ([0.9] * 14 + [0.2, 0.2, 0.2, 0.2], "degraded", 4),
        ([0.9] * 14 + [0.4, 0.4, 0.4], "degraded", 3),
        ([0.9] * 14 + [0.5, 0.5, 0.5], "ok", 0),  # exactly 50% is not below
        ([0.9] * 13 + [0.2, 0.2, 0.2], "ok", 0),  # only 13 baseline days: no verdict
    ],
)
def test_rule(rates: list[float], status: str, run: int) -> None:
    result = evaluate_fill(_history(rates), TODAY)
    assert result.status == status
    assert result.run == run


def test_needs_min_baseline_days() -> None:
    result = evaluate_fill(_history([0.9] * 10 + [0.0] * 3), TODAY)
    assert result.status == "ok"
    assert result.baseline is None


def test_baseline_is_mean_rate_excluding_recent_run() -> None:
    result = evaluate_fill(_history([0.8] * 14 + [0.1, 0.1, 0.1]), TODAY)
    assert result.baseline == pytest.approx(0.8)
    assert result.status == "degraded"


def test_naturally_low_baseline_does_not_fire() -> None:
    # A source that fills ~2% of the time: 0.0 days are not "below 50% of baseline" by much.
    result = evaluate_fill(_history([0.0] * 17), TODAY)
    assert result.status == "ok"
    result = evaluate_fill(_history([0.02] * 14 + [0.0, 0.0, 0.0]), TODAY)
    assert result.status == "ok"


def test_missing_days_break_the_run() -> None:
    hist = _history([0.9] * 14 + [0.1, 0.1, 0.1])
    del hist[-2]  # a gap in the middle of the run
    assert evaluate_fill(hist, TODAY).status == "ok"


def test_days_with_zero_total_break_the_run_and_skip_baseline() -> None:
    hist = _history([0.9] * 14 + [0.1, 0.1, 0.1])
    hist[-2] = (hist[-2][0], 0, 0)
    assert evaluate_fill(hist, TODAY).status == "ok"


def test_today_is_ignored_and_stale_history_is_ok() -> None:
    hist = _history([0.9] * 14 + [0.1, 0.1, 0.1])
    hist.append((TODAY, 0, 100))
    assert evaluate_fill(hist, TODAY).status == "degraded"
    old = _history([0.9] * 14 + [0.1, 0.1, 0.1], end=TODAY - timedelta(days=5))
    assert evaluate_fill(old, TODAY).status == "ok"


def test_custom_thresholds() -> None:
    hist = _history([0.9] * 7 + [0.1, 0.1])
    result = evaluate_fill(hist, TODAY, bad_days=2, min_baseline_days=7)
    assert result.status == "degraded"
    assert result.run == 2
