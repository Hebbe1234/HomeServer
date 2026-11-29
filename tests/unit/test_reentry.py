from datetime import UTC, date, datetime, timedelta

from homeserver.away import AwayWindow
from homeserver.reentry import (
    MAX_LINES,
    Entry,
    WeatherNow,
    before_you_go,
    reentry,
    reentry_state,
)

START = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
END = datetime(2026, 12, 15, 8, 0, tzinfo=UTC)
TRIP = AwayWindow(START, END, "calendar", "Ferie")


def d(day: int) -> date:
    return date(2026, 12, day)


def state(now: datetime, windows: list[AwayWindow] | None = None) -> str:
    return reentry_state(now, [TRIP] if windows is None else windows, 3, 2)[0]


def test_state_edges() -> None:
    assert state(START - timedelta(days=3, seconds=1)) == "none"
    assert state(START - timedelta(days=3)) == "before"
    assert state(START - timedelta(seconds=1)) == "before"
    assert state(START) == "away"
    assert state(END - timedelta(seconds=1)) == "away"
    assert state(END) == "back"
    assert state(END + timedelta(days=2) - timedelta(seconds=1)) == "back"
    assert state(END + timedelta(days=2)) == "none"


def test_state_without_windows_is_none() -> None:
    assert reentry_state(START, [], 3, 2) == ("none", None)


def test_state_returns_the_window_and_ongoing_presence_counts_as_away() -> None:
    assert reentry_state(START, [TRIP], 3, 2) == ("away", TRIP)
    ongoing = AwayWindow(START, END, "presence")
    assert reentry_state(END, [ongoing], 3, 2)[0] == "away"
    assert reentry_state(END, [TRIP], 3, 2)[0] == "back"


def test_state_prefers_away_then_before_then_back() -> None:
    next_trip = AwayWindow(END + timedelta(days=1), END + timedelta(days=4), "calendar")
    assert reentry_state(END, [TRIP, next_trip], 3, 2)[0] == "before"
    assert reentry_state(END, [TRIP, next_trip], 3, 2)[1] == next_trip


def test_before_you_go_collects_what_falls_inside_the_window() -> None:
    loans = [
        Entry("loan", "Due inside", d(12)),
        Entry("loan", "Due after", d(20)),
        Entry("loan", "Due before today", d(5)),
    ]
    birthdays = [Entry("birthday", "Anna", d(11)), Entry("birthday", "Bo", d(30))]
    tasks = [Entry("task", "Pay", d(13)), Entry("task", "Later", d(25)), Entry("task", "No", None)]
    out = before_you_go(TRIP, d(8), loans, birthdays, tasks, WeatherNow(3.5, 3))

    assert [e.title for e in out.loans] == ["Due inside"]
    assert [e.title for e in out.birthdays] == ["Anna"]
    assert [e.title for e in out.tasks] == ["Pay"]
    assert out.weather == WeatherNow(3.5, 3)


def test_before_you_go_includes_the_window_end_day_and_today() -> None:
    loans = [Entry("loan", "Today", d(8)), Entry("loan", "Last day", d(15))]
    out = before_you_go(TRIP, d(8), loans, [], [], None)
    assert [e.title for e in out.loans] == ["Today", "Last day"]
    assert out.weather is None


def test_reentry_ranks_overdue_loans_before_tasks_and_birthdays() -> None:
    entries = [
        Entry("birthday", "Anna", d(12)),
        Entry("task", "Today task", d(15)),
        Entry("loan", "Overdue book", d(14)),
        Entry("reservation", "Ready book", d(20)),
    ]
    out = reentry(d(15), entries, day_one=False)
    assert [e.title for e in out.lines] == ["Overdue book", "Today task", "Ready book", "Anna"]
    assert [e.reason for e in out.lines] == ["overdue", "due_today", "ready", "missed"]
    assert out.hidden_overdue == 0


def test_reentry_never_exceeds_the_cap() -> None:
    entries = [Entry("loan", f"Book {i}", d(1 + i)) for i in range(9)]
    out = reentry(d(15), entries, day_one=False)
    assert len(out.lines) == MAX_LINES == 5
    assert len(out.show_all) == 9
    assert out.hidden_overdue == 4


def test_overdue_tasks_only_in_show_all() -> None:
    entries = [Entry("task", f"Old {i}", d(1 + i)) for i in range(3)]
    entries.append(Entry("task", "Today", d(15)))
    out = reentry(d(15), entries, day_one=False)
    assert [e.title for e in out.lines] == ["Today"]
    assert out.hidden_overdue == 3
    assert {e.title for e in out.show_all} == {"Old 0", "Old 1", "Old 2", "Today"}


def test_day_one_is_lighter() -> None:
    entries = [Entry("loan", f"Book {i}", d(1 + i)) for i in range(9)]
    out = reentry(d(15), entries, day_one=True)
    assert len(out.lines) == 3
    assert len(out.show_all) == 9


def test_reentry_ignores_undated_and_future_tasks_and_far_loans() -> None:
    entries = [
        Entry("task", "Undated", None),
        Entry("task", "Future", d(20)),
        Entry("loan", "Far", d(30)),
    ]
    out = reentry(d(15), entries, day_one=False)
    assert out.lines == [] and out.show_all == [] and out.hidden_overdue == 0
