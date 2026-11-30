from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from homeserver.away import AwayWindow
from homeserver.core.config import Settings
from homeserver.welfare import WelfareState, evaluate

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
OK = WelfareState()


def hours(n: float) -> timedelta:
    return timedelta(hours=n)


def settings(**kw: Any) -> Settings:
    kw.setdefault("welfare_enabled", True)
    return Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5, **kw)


def run(
    signals: Mapping[str, datetime | None],
    state: WelfareState,
    now: datetime,
    *,
    away: list[AwayWindow] | None = None,
    snooze: datetime | None = None,
    s: Settings | None = None,
) -> tuple[WelfareState, tuple[str, ...]]:
    out = evaluate(signals, state, now, s or settings(), away or [], snooze)
    return out.state, out.actions


def test_defaults() -> None:
    s = settings(welfare_enabled=False)
    assert (s.welfare_enabled, s.welfare_nudge_after_hours, s.welfare_alert_after_hours) == (
        False,
        36,
        12,
    )


def test_disabled_is_always_ok() -> None:
    old = {"todoist": T0 - hours(500)}
    nudging = WelfareState("nudge", T0 - hours(20))
    assert run(old, OK, T0, s=settings(welfare_enabled=False)) == (OK, ())
    assert run(old, nudging, T0, s=settings(welfare_enabled=False)) == (OK, ())


def test_fresh_signal_keeps_ok() -> None:
    sig = {"todoist": T0 - hours(35.9), "garmin": T0 - hours(200)}
    assert run(sig, OK, T0) == (OK, ())


def test_freshest_signal_counts_even_if_others_are_missing() -> None:
    assert run({"a": None, "b": T0 - hours(1), "c": None}, OK, T0) == (OK, ())


def test_no_signals_at_all_stays_ok() -> None:
    assert run({}, OK, T0) == (OK, ())
    assert run({"a": None}, OK, T0) == (OK, ())


def test_nudge_exactly_at_threshold() -> None:
    state, actions = run({"a": T0 - hours(36)}, OK, T0)
    assert state == WelfareState("nudge", nudged_at=T0)
    assert actions == ("nudge",)


def test_nudge_fires_once() -> None:
    nudged = WelfareState("nudge", nudged_at=T0)
    state, actions = run({"a": T0 - hours(40)}, nudged, T0 + hours(11.9))
    assert (state, actions) == (nudged, ())


def test_alert_after_nudge_plus_second_interval() -> None:
    nudged = WelfareState("nudge", nudged_at=T0)
    state, actions = run({"a": T0 - hours(40)}, nudged, T0 + hours(12))
    assert state == WelfareState("alert", nudged_at=T0, alerted_at=T0 + hours(12))
    assert actions == ("alert",)


def test_alert_never_fires_twice_in_an_episode() -> None:
    alerted = WelfareState("alert", nudged_at=T0, alerted_at=T0 + hours(12))
    for extra in (0, 1, 24, 500):
        assert run({"a": T0 - hours(40)}, alerted, T0 + hours(12 + extra)) == (alerted, ())


def test_alert_is_not_skipped_to_from_ok_even_when_silence_is_long() -> None:
    state, actions = run({"a": T0 - hours(500)}, OK, T0)
    assert (state.level, actions) == ("nudge", ("nudge",))


@pytest.mark.parametrize(
    "state",
    [WelfareState("nudge", nudged_at=T0 - hours(5)), WelfareState("alert", T0 - hours(20), T0)],
)
def test_fresh_signal_resets_to_ok(state: WelfareState) -> None:
    assert run({"a": T0 + hours(1) - hours(2)}, state, T0 + hours(1)) == (OK, ())


def test_new_episode_after_reset_can_nudge_again() -> None:
    state, _ = run({"a": T0 - hours(40)}, OK, T0)
    state, _ = run({"a": T0 + hours(1)}, state, T0 + hours(2))
    assert state == OK
    later = T0 + hours(2 + 36)
    state, actions = run({"a": T0 + hours(1)}, state, later)
    assert (state.level, actions) == ("nudge", ("nudge",))


def test_away_window_covering_now_keeps_ok_and_resets() -> None:
    win = AwayWindow(T0 - hours(100), T0 + hours(50), "calendar", "Ferie")
    old = {"a": T0 - hours(90)}
    assert run(old, OK, T0, away=[win]) == (OK, ())
    assert run(old, WelfareState("alert", T0 - hours(30), T0), T0, away=[win]) == (OK, ())


def test_away_window_end_is_exclusive_and_clock_restarts_there() -> None:
    win = AwayWindow(T0 - hours(100), T0 - hours(10), "calendar")
    old = {"a": T0 - hours(90)}
    assert run(old, OK, T0, away=[win]) == (OK, ())  # back only 10 h
    state, actions = run(old, OK, T0 + hours(26), away=[win])  # 36 h after return
    assert (state.level, actions) == ("nudge", ("nudge",))
    state, _ = run(old, OK, T0 + hours(25.9), away=[win])
    assert state == OK


def test_away_window_in_the_future_does_not_matter() -> None:
    win = AwayWindow(T0 + hours(1), T0 + hours(100), "calendar")
    assert run({"a": T0 - hours(40)}, OK, T0, away=[win])[1] == ("nudge",)


def test_snooze_until_holds_ok_then_restarts_the_clock() -> None:
    until = T0 + hours(10)
    old = {"a": T0 - hours(100)}
    assert run(old, OK, T0, snooze=until) == (OK, ())
    assert run(old, WelfareState("nudge", T0 - hours(3)), T0, snooze=until) == (OK, ())
    assert run(old, OK, until + hours(35.9), snooze=until) == (OK, ())
    assert run(old, OK, until + hours(36), snooze=until)[1] == ("nudge",)


def test_snooze_in_the_past_only_restarts_the_clock() -> None:
    old = {"a": T0 - hours(100)}
    short = settings(welfare_nudge_after_hours=1)
    assert run(old, OK, T0, snooze=T0 - hours(0.5), s=short)[1] == ()
    assert run(old, OK, T0, snooze=T0 - hours(1), s=short)[1] == ("nudge",)


def test_custom_thresholds() -> None:
    s = settings(welfare_nudge_after_hours=2, welfare_alert_after_hours=1)
    state, actions = run({"a": T0 - hours(2)}, OK, T0, s=s)
    assert actions == ("nudge",)
    assert run({"a": T0 - hours(2)}, state, T0 + hours(0.9), s=s)[1] == ()
    assert run({"a": T0 - hours(2)}, state, T0 + hours(1), s=s)[1] == ("alert",)


def test_naive_state_is_not_needed_nudged_at_missing_is_repaired() -> None:
    broken = WelfareState("nudge")
    state, actions = run({"a": T0 - hours(40)}, broken, T0)
    assert (state.level, state.nudged_at, actions) == ("nudge", T0, ())
