from datetime import date, timedelta

import pytest

from homeserver.pruning import (
    MIN_HISTORY_DAYS,
    MIN_RUNS,
    MIN_VIEWS,
    Subject,
    verdict,
)

TODAY = date(2026, 12, 9)
OLD = TODAY - timedelta(days=80)


def source(**kw: object) -> Subject:
    base: dict[str, object] = {
        "kind": "source",
        "name": "fuel",
        "first_seen": OLD,
        "uses": 0,
        "runs": 90,
        "failed_runs": 0,
        "rows_stored": 500,
    }
    base.update(kw)
    return Subject(**base)  # type: ignore[arg-type]


def screen(**kw: object) -> Subject:
    base: dict[str, object] = {"kind": "screen", "name": "fuel", "first_seen": OLD, "views": 100}
    base.update(kw)
    return Subject(**base)  # type: ignore[arg-type]


def test_zero_use_and_many_failures_retires() -> None:
    v = verdict(source(failed_runs=60), TODAY)
    assert v.verdict == "retire"
    assert "60 of 90" in v.reason


def test_zero_use_and_healthy_mutes() -> None:
    assert verdict(source(), TODAY).verdict == "mute"


def test_used_source_is_kept_even_when_failing() -> None:
    assert verdict(source(uses=30, failed_runs=80), TODAY).verdict == "keep"


def test_low_use_and_failing_mutes() -> None:
    assert verdict(source(uses=2, failed_runs=60), TODAY).verdict == "mute"


def test_failure_rate_boundary() -> None:
    assert verdict(source(failed_runs=44), TODAY).verdict == "mute"  # 44/90 < half
    assert verdict(source(failed_runs=45), TODAY).verdict == "retire"  # exactly half


def test_too_little_history_is_keep() -> None:
    v = verdict(source(first_seen=TODAY - timedelta(days=MIN_HISTORY_DAYS - 1)), TODAY)
    assert (v.verdict, v.reason) == ("keep", "not enough data")
    old_enough = source(first_seen=TODAY - timedelta(days=MIN_HISTORY_DAYS), failed_runs=60)
    assert verdict(old_enough, TODAY).verdict == "retire"


def test_too_few_runs_is_keep() -> None:
    v = verdict(source(runs=MIN_RUNS - 1, failed_runs=MIN_RUNS - 1), TODAY)
    assert (v.verdict, v.reason) == ("keep", "not enough data")
    assert verdict(source(runs=MIN_RUNS, failed_runs=MIN_RUNS), TODAY).verdict == "retire"


def test_no_first_seen_is_keep() -> None:
    assert verdict(source(first_seen=None), TODAY).reason == "not enough data"


@pytest.mark.parametrize("name", ["backup", "health", "server-health", "auth", "runway", "run-log"])
def test_exempt_always_keep(name: str) -> None:
    v = verdict(source(name=name, failed_runs=90), TODAY)
    assert (v.verdict, v.reason) == ("keep", "exempt")
    assert verdict(screen(name=name, actions=0), TODAY).verdict == "keep"


def test_screen_never_acted_on_mutes() -> None:
    assert verdict(screen(), TODAY).verdict == "mute"
    assert verdict(screen(actions=1), TODAY).verdict == "keep"


def test_screen_view_guard() -> None:
    v = verdict(screen(views=MIN_VIEWS - 1), TODAY)
    assert (v.verdict, v.reason) == ("keep", "not enough data")
    assert verdict(screen(views=MIN_VIEWS), TODAY).verdict == "mute"


def test_screen_is_never_retired() -> None:
    assert verdict(screen(views=500), TODAY).verdict != "retire"
