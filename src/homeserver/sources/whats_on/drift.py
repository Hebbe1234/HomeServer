"""Scraper drift sentinel: compares an adapter's run with its own rolling baseline.

A layout change rarely raises an error, the parser just finds fewer events. Pure functions only;
the source stores the stats and appends the result text to `partial_error`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from statistics import median

from homeserver.sources.whats_on.event import Event

BASELINE_RUNS = 14  # the baseline is the median of this many latest runs
KEEP_RUNS = 30  # stored runs per adapter
MIN_HISTORY = 5  # no verdict before this many earlier runs
MIN_BASELINE = 4  # smaller venues are too noisy to judge on volume
DROP_RATIO = 0.5
MIN_VALID_SHARE = 0.8


@dataclass(frozen=True)
class RunStats:
    count: int
    valid_share: float  # events with a title, a url and a start, 1.0 when there are none
    median_span_days: float | None  # median days from now to the event start


def run_stats(events: Sequence[Event], now: datetime) -> RunStats:
    if not events:
        return RunStats(0, 1.0, None)
    valid = sum(1 for e in events if e.title.strip() and e.url and e.url.strip())
    spans = [(e.start - now).total_seconds() / 86400 for e in events]
    return RunStats(len(events), valid / len(events), round(float(median(spans)), 1))


def detect_drift(name: str, current: RunStats, history: Sequence[RunStats]) -> str | None:
    """Text describing the drift, or None. `history` are earlier runs, newest first."""
    if len(history) < MIN_HISTORY:
        return None
    baseline = median(s.count for s in history[:BASELINE_RUNS])
    usually = f"{baseline:g}"
    if baseline >= MIN_BASELINE:
        if current.count == 0:
            return f"{name}: 0 events (usually {usually})"
        if current.count < DROP_RATIO * baseline:
            return f"{name}: {current.count} events (usually {usually})"
    if current.count and current.valid_share < MIN_VALID_SHARE:
        return f"{name}: only {current.valid_share:.0%} of events have title, link and date"
    return None
