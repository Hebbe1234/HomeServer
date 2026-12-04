"""Quiet failure sentinel: a source that still runs but stops filling a field.

`evaluate_fill` is the pure alert rule over the daily `field_fill` history (how many of a source's
records had the field filled): it fires when the fill rate has sat below half its own baseline for
several days in a row. A single gap, or a source whose field is naturally rarely filled, does not.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

BASELINE_WINDOW_DAYS = 28
DROP_FACTOR = 0.5
# Below this mean rate the field is naturally rare, so "half of baseline" says nothing.
MIN_BASELINE_RATE = 0.1


@dataclass(frozen=True)
class FillVerdict:
    status: Literal["ok", "degraded"]
    baseline: float | None  # mean fill rate before the run; None without enough history
    run: int  # consecutive days up to yesterday below half the baseline


def evaluate_fill(
    history: Iterable[tuple[date, int, int]],
    today: date,
    bad_days: int = 3,
    min_baseline_days: int = 14,
) -> FillVerdict:
    """Judge a field from (day, filled, total) rows; today (incomplete) and later are ignored."""
    rates = {day: filled / total for day, filled, total in history if total > 0 and day < today}
    yesterday = today - timedelta(days=1)
    baseline_end = yesterday - timedelta(days=bad_days)
    baseline_start = baseline_end - timedelta(days=BASELINE_WINDOW_DAYS - 1)
    base = [r for d, r in rates.items() if baseline_start <= d <= baseline_end]
    if len(base) < min_baseline_days:
        return FillVerdict("ok", None, 0)
    baseline = sum(base) / len(base)
    if baseline < MIN_BASELINE_RATE:
        return FillVerdict("ok", baseline, 0)
    run = 0
    day = yesterday
    while day in rates and rates[day] < DROP_FACTOR * baseline:
        run += 1
        day -= timedelta(days=1)
    return FillVerdict("degraded" if run >= bad_days else "ok", baseline, run)
