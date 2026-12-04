from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homeserver.week_margin import (
    MarginEvent,
    MarginTask,
    compute_week_margin,
    day_margin,
    rank_candidates,
    review_margin_line,
)

TZ = ZoneInfo("Europe/Copenhagen")
SUN = date(2026, 12, 6)  # a Sunday
MON = date(2026, 12, 7)
NOW = datetime(2026, 12, 6, 19, 0, tzinfo=TZ)
COMMUTE = [(time(6, 30), time(8, 30), "home_to_work"), (time(15), time(17, 30), "work_to_home")]


def ev(day: date, start: str, end: str | None, title: str = "x", all_day: bool = False):
    s = f"{day.isoformat()}T{start}" if not all_day else day.isoformat()
    e = f"{day.isoformat()}T{end}" if end else None
    return MarginEvent(title, s, e, all_day)


def test_empty_day_is_fourteen_hours() -> None:
    assert day_margin(SUN, []).free_minutes == 14 * 60


def test_overlapping_events_are_merged() -> None:
    d = day_margin(SUN, [ev(SUN, "09:00", "11:00"), ev(SUN, "10:00", "12:00")])
    assert d.busy_minutes == 180


def test_all_day_event_does_not_block() -> None:
    assert day_margin(SUN, [ev(SUN, "", None, all_day=True)]).free_minutes == 840


def test_missing_duration_counts_one_hour() -> None:
    assert day_margin(SUN, [ev(SUN, "09:00", None)]).busy_minutes == 60


def test_event_clipped_to_waking_hours() -> None:
    assert day_margin(SUN, [ev(SUN, "06:00", "09:00")]).busy_minutes == 60


def test_commute_only_on_weekdays() -> None:
    assert day_margin(MON, [], commute=COMMUTE).busy_minutes == 30 + 150
    assert day_margin(SUN, [], commute=COMMUTE).busy_minutes == 0


def test_tasks_timed_and_dateonly() -> None:
    tasks = [
        MarginTask("a", f"{SUN}T10:00:00", 30),
        MarginTask("b", f"{SUN}T10:15:00", None),  # 60 default, merges with a
        MarginTask("c", f"{SUN}", 45),
        MarginTask("d", f"{SUN}", None),  # no duration, ignored
    ]
    assert day_margin(SUN, [], tasks).busy_minutes == 75 + 45


def _history(weeks: int, hours_each: int = 4) -> list[MarginEvent]:
    out = []
    for n in range(1, weeks + 1):
        d = SUN - timedelta(days=7 * n)
        out.append(ev(d, "09:00", f"{9 + hours_each:02d}:00"))
    return out


def test_short_history_gives_no_verdict() -> None:
    r = compute_week_margin([ev(SUN, "08:00", "22:00")], [], _history(3), NOW, tz=TZ)
    assert r.squeezed is None and r.baseline_minutes is None and r.history_weeks == 3


def test_normal_week() -> None:
    r = compute_week_margin([ev(MON, "09:00", "13:00")], [], _history(8), NOW, tz=TZ)
    assert r.history_weeks == 8
    assert r.baseline_minutes == 7 * 840 - 240
    assert r.squeezed is False


def test_squeezed_week_names_blockers_and_overloaded_day() -> None:
    week = [
        ev(MON, "08:00", "20:00", "Conference"),
        ev(MON + timedelta(days=1), "09:00", "17:00", "Workshop"),
        ev(MON + timedelta(days=2), "09:00", "15:00", "Trip"),
        ev(MON + timedelta(days=3), "09:00", "10:00", "Dentist"),
    ]
    for i in range(7):
        week.append(ev(SUN + timedelta(days=i), "20:00", "22:00", f"dinner{i}"))
    r = compute_week_margin(week, [], _history(8), NOW, COMMUTE, TZ)
    assert r.squeezed is True
    assert [b.title for b in r.blockers] == ["Conference", "Workshop", "Trip"]
    assert r.overloaded_day == MON


def test_threshold_is_strictly_below_75_percent() -> None:
    base = 7 * 840 - 240
    week = [ev(SUN + timedelta(days=i), "08:00", "22:00") for i in range(3)]
    r = compute_week_margin(week, [], _history(8), NOW, tz=TZ)
    assert r.total_minutes == 4 * 840
    assert r.squeezed is (0.75 * base > 4 * 840)


def test_candidates_rank_tasks_and_skipped_events_together() -> None:
    found = rank_candidates(
        [("Call bank", 3), ("Sort photos", 6)],
        [("Pottery class", 2.6), ("Dentist", 1.4)],
        [("Pottery class 19:00", MON), ("Team lunch", MON)],
    )
    assert [(c.kind, c.title) for c in found] == [
        ("event", "Pottery class 19:00"),
        ("task", "Sort photos"),
        ("task", "Call bank"),
    ]
    assert found[0].day == MON
    assert found[1].day is None


def test_candidates_capped_at_three_and_empty_without_data() -> None:
    tasks = [(f"task {n}", 3 + n) for n in range(5)]
    assert len(rank_candidates(tasks, [], [])) == 3
    assert rank_candidates([], [], []) == ()
    assert rank_candidates([], [("Pottery", 2.0)], [("Yoga", MON)]) == ()


MONDAY = date(2026, 11, 30)


def _week_events(monday: date, hours: int) -> list[MarginEvent]:
    return [ev(monday, "08:00", f"{8 + hours}:00" if hours >= 2 else "10:00")]


def test_review_line_uses_week_history_and_baseline() -> None:
    history = [e for n in range(1, 9) for e in _week_events(MONDAY - timedelta(days=7 * n), 2)]
    history += _week_events(MONDAY, 4)
    # 7 days x 14 h minus the 4 h event; baseline weeks have 2 h events
    assert review_margin_line(MONDAY, history, tz=TZ) == (
        "Last week had 94 free hours (a normal week has 96)"
    )


def test_review_line_without_baseline_history_drops_comparison() -> None:
    assert review_margin_line(MONDAY, _week_events(MONDAY, 4), tz=TZ) == (
        "Last week had 94 free hours"
    )


def test_review_line_is_none_without_stored_events() -> None:
    assert review_margin_line(MONDAY, [], tz=TZ) is None
