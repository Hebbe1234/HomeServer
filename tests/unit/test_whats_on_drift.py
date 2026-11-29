from datetime import UTC, datetime, timedelta

from homeserver.sources.whats_on.drift import RunStats, detect_drift, run_stats
from homeserver.sources.whats_on.event import Event

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def hist(*counts: int, share: float = 1.0) -> list[RunStats]:
    return [RunStats(c, share, 10.0) for c in counts]


def stats(count: int, share: float = 1.0) -> RunStats:
    return RunStats(count, share, 10.0)


def test_drop_below_half_of_baseline_flags() -> None:
    assert (
        detect_drift("nordkraft", stats(5), hist(*[12] * 6)) == "nordkraft: 5 events (usually 12)"
    )
    assert detect_drift("nordkraft", stats(6), hist(*[12] * 6)) is None


def test_zero_events_flags_with_baseline_of_four() -> None:
    assert detect_drift("biffen", stats(0), hist(*[4] * 5)) == "biffen: 0 events (usually 4)"


def test_small_venue_floor_never_flags() -> None:
    assert detect_drift("tiny", stats(0), hist(*[3] * 10)) is None
    assert detect_drift("tiny", stats(1), hist(3, 2, 3, 2, 3)) is None


def test_low_valid_share_flags() -> None:
    msg = detect_drift("x", stats(10, 0.7), hist(*[10] * 6))
    assert msg is not None and "70%" in msg
    assert detect_drift("x", stats(10, 0.8), hist(*[10] * 6)) is None
    assert detect_drift("tiny", stats(2, 0.5), hist(2, 2, 2, 2, 2)) is not None


def test_first_five_runs_never_flag() -> None:
    assert detect_drift("x", stats(0), hist(*[12] * 4)) is None
    assert detect_drift("x", stats(0), []) is None
    assert detect_drift("x", stats(0), hist(*[12] * 5)) is not None


def test_baseline_uses_median_of_latest_runs() -> None:
    # one outlier day in the history does not move the median
    assert detect_drift("x", stats(10), hist(0, 12, 12, 12, 12, 12)) is None


def _ev(title: str, url: str | None, days: int) -> Event:
    return Event(kind="film", title=title, venue="v", start=NOW + timedelta(days=days), url=url)


def test_run_stats() -> None:
    s = run_stats([_ev("a", "u", 1), _ev("b", None, 3), _ev(" ", "u", 5), _ev("d", "u", 7)], NOW)
    assert s.count == 4
    assert s.valid_share == 0.5
    assert s.median_span_days == 4.0
    assert run_stats([], NOW) == RunStats(0, 1.0, None)
