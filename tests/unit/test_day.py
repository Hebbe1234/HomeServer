from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from homeserver.queries import (
    DayItem,
    EventListResult,
    EventResult,
    TaskListResult,
    TaskResult,
    WeatherResult,
    build_day,
)

CPH = ZoneInfo("Europe/Copenhagen")  # UTC+1 in November
NOW = datetime(2026, 11, 23, 18, 42, tzinfo=UTC)  # 19:42 in Copenhagen
TODAY = date(2026, 11, 23)
AS_OF = datetime(2026, 11, 23, 18, 30, tzinfo=UTC)


def task(task_id: str, content: str, due: str | None, priority: int = 1) -> TaskResult:
    return TaskResult(id=task_id, content=content, due=due, priority=priority, project_id="p")


def event(
    event_id: str, summary: str, start: str, end: str | None = None, all_day: bool = False
) -> EventResult:
    return EventResult(id=event_id, summary=summary, start=start, end=end or start, all_day=all_day)


def tasks_of(*items: TaskResult, stale: bool = False) -> TaskListResult:
    return TaskListResult(tasks=list(items), as_of=AS_OF, stale=stale)


def events_of(*items: EventResult, stale: bool = False) -> EventListResult:
    return EventListResult(events=list(items), as_of=AS_OF, stale=stale)


def day(
    target: date = TODAY,
    tasks: TaskListResult | None = None,
    events: EventListResult | None = None,
    weather: WeatherResult | None = None,
):
    return build_day(target, NOW, CPH, tasks, events, weather)


def ids(items: list[DayItem]) -> list[str]:
    return [i.id for i in items]


def test_empty_day_when_no_source_has_data() -> None:
    result = day()
    assert result.in_window is True
    assert result.items == [] and result.tomorrow_preview == [] and result.weather is None
    assert {name: s.available for name, s in result.sources.items()} == {
        "weather": False,
        "todoist": False,
        "gcal": False,
    }


def test_order_is_overdue_all_day_timed_then_anytime() -> None:
    result = day(
        tasks=tasks_of(
            task("anytime", "Book train", "2026-11-23"),
            task("late", "Pay bill", "2026-11-20"),
            task("t21", "Call mum", "2026-11-23T20:00:00Z"),  # 21:00 local
        ),
        events=events_of(
            event("e2030", "Padel", "2026-11-23T20:30:00+01:00", "2026-11-23T21:30:00+01:00"),
            event("allday", "Holiday", "2026-11-23", "2026-11-24", all_day=True),
            event("e0900", "Standup", "2026-11-23T09:00:00+01:00", "2026-11-23T09:30:00+01:00"),
        ),
    )
    assert ids(result.items) == ["late", "allday", "e0900", "e2030", "t21", "anytime"]
    assert [i.group for i in result.items] == [
        "overdue",
        "all_day",
        "timed",
        "timed",
        "timed",
        "anytime",
    ]


def test_item_fields_for_an_event_and_a_task() -> None:
    result = day(
        tasks=tasks_of(task("t1", "Call mum", "2026-11-23T20:00:00Z", priority=4)),
        events=events_of(
            event("e1", "Padel", "2026-11-23T20:30:00+01:00", "2026-11-23T21:30:00+01:00")
        ),
    )
    e, t = result.items
    assert (e.kind, e.title, e.start, e.end, e.priority) == (
        "event",
        "Padel",
        "2026-11-23T20:30:00+01:00",
        "2026-11-23T21:30:00+01:00",
        None,
    )
    assert (t.kind, t.title, t.start, t.priority) == (
        "task",
        "Call mum",
        "2026-11-23T21:00:00+01:00",
        4,
    )


def test_timed_items_know_whether_they_are_ended_current_or_upcoming() -> None:
    result = day(
        tasks=tasks_of(task("t18", "Earlier", "2026-11-23T17:00:00Z")),  # 18:00 local, past
        events=events_of(
            event("past", "Standup", "2026-11-23T09:00:00+01:00", "2026-11-23T10:00:00+01:00"),
            event("now", "Dinner", "2026-11-23T19:00:00+01:00", "2026-11-23T20:00:00+01:00"),
            event("next", "Padel", "2026-11-23T20:30:00+01:00", "2026-11-23T21:30:00+01:00"),
        ),
    )
    assert {i.id: i.state for i in result.items} == {
        "past": "ended",
        "t18": "ended",
        "now": "current",
        "next": "upcoming",
    }


def test_state_is_only_set_for_today() -> None:
    result = day(
        date(2026, 11, 24), events=events_of(event("e", "Later", "2026-11-24T10:00:00+01:00"))
    )
    assert [i.state for i in result.items] == [None]


def test_overdue_tasks_show_on_today_only() -> None:
    tasks = tasks_of(task("late", "Pay bill", "2026-11-20"))
    assert ids(day(TODAY, tasks=tasks).items) == ["late"]
    assert day(date(2026, 11, 24), tasks=tasks).items == []


def test_a_task_due_earlier_today_is_not_overdue() -> None:
    result = day(tasks=tasks_of(task("t", "Morning", "2026-11-23T07:00:00Z")))
    assert [(i.group, i.state) for i in result.items] == [("timed", "ended")]


def test_overdue_tasks_are_ordered_by_due_date_then_priority() -> None:
    result = day(
        tasks=tasks_of(
            task("a", "A", "2026-11-21", priority=1),
            task("b", "B", "2026-11-19", priority=1),
            task("c", "C", "2026-11-21", priority=4),
        )
    )
    assert ids(result.items) == ["b", "c", "a"]


def test_anytime_tasks_are_ordered_urgent_first_then_by_text() -> None:
    result = day(
        tasks=tasks_of(
            task("b", "Beta", "2026-11-23"),
            task("a", "Alpha", "2026-11-23"),
            task("u", "Zulu", "2026-11-23", priority=4),
        )
    )
    assert ids(result.items) == ["u", "a", "b"]


def test_at_the_same_minute_events_come_before_tasks() -> None:
    result = day(
        tasks=tasks_of(task("t", "Task", "2026-11-23T20:00:00Z")),
        events=events_of(event("e", "Event", "2026-11-23T21:00:00+01:00")),
    )
    assert ids(result.items) == ["e", "t"]


def test_tasks_without_a_due_date_are_not_on_the_timeline() -> None:
    assert day(tasks=tasks_of(task("t", "Someday", None))).items == []


def test_an_event_crossing_midnight_shows_on_both_days() -> None:
    late = events_of(event("e", "Party", "2026-11-23T23:00:00+01:00", "2026-11-24T01:00:00+01:00"))
    assert ids(day(TODAY, events=late).items) == ["e"]
    assert ids(day(date(2026, 11, 24), events=late).items) == ["e"]
    assert day(date(2026, 11, 25), events=late).items == []


def test_an_event_ending_exactly_at_midnight_does_not_show_on_the_next_day() -> None:
    ends = events_of(event("e", "Late", "2026-11-23T22:00:00+01:00", "2026-11-24T00:00:00+01:00"))
    assert ids(day(date(2026, 11, 24), events=ends).items) == []


def test_all_day_events_cover_each_day_up_to_the_exclusive_end() -> None:
    trip = events_of(event("trip", "Trip", "2026-11-23", "2026-11-26", all_day=True))
    assert [bool(day(date(2026, 11, d), events=trip).items) for d in (22, 23, 24, 25, 26)] == [
        False,
        True,
        True,
        True,
        False,
    ]


def test_days_are_cut_in_the_home_time_zone_not_utc() -> None:
    # 23:30 UTC on the 23rd is 00:30 on the 24th in Copenhagen
    after_midnight = events_of(event("e", "Night", "2026-11-23T23:30:00Z"))
    assert day(TODAY, events=after_midnight).items == []
    assert ids(day(date(2026, 11, 24), events=after_midnight).items) == ["e"]


def test_task_times_are_converted_and_floating_times_are_local() -> None:
    result = day(
        date(2026, 11, 24),
        tasks=tasks_of(
            task("utc", "UTC", "2026-11-24T07:00:00Z"),  # 08:00 local
            task("float", "Floating", "2026-11-24T09:15:00"),  # already local
        ),
    )
    assert [(i.id, i.start) for i in result.items] == [
        ("utc", "2026-11-24T08:00:00+01:00"),
        ("float", "2026-11-24T09:15:00+01:00"),
    ]


def test_the_window_is_today_through_thirteen_days_ahead() -> None:
    events = events_of(event("e", "x", "2026-12-06T10:00:00+01:00"))
    inside = day(date(2026, 12, 6), events=events)  # today + 13
    assert inside.in_window is True and ids(inside.items) == ["e"]
    for outside in (date(2026, 11, 22), date(2026, 12, 7)):
        result = day(outside, events=events_of(event("e", "x", f"{outside}T10:00:00+01:00")))
        assert result.in_window is False
        assert result.items == [] and result.tomorrow_preview == [] and result.weather is None


def test_weather_is_shown_on_today_only() -> None:
    weather = WeatherResult(
        temperature_c=7.0, wind_kmh=18.0, weather_code=61, as_of=AS_OF, stale=False
    )
    assert day(TODAY, weather=weather).weather == weather
    assert day(date(2026, 11, 24), weather=weather).weather is None


def test_tomorrow_preview_has_the_first_three_items_of_the_next_day() -> None:
    result = day(
        tasks=tasks_of(
            task("late", "Overdue", "2026-11-20"), task("tt", "Tomorrow task", "2026-11-24")
        ),
        events=events_of(
            event("a", "A", "2026-11-24T08:00:00+01:00"),
            event("b", "B", "2026-11-24T09:00:00+01:00"),
            event("c", "C", "2026-11-24T10:00:00+01:00"),
            event("today", "Today", "2026-11-23T21:00:00+01:00"),
        ),
    )
    assert ids(result.items) == ["late", "today"]
    # the date-only task sorts after the timed events, so it is cut off by the limit of three
    assert ids(result.tomorrow_preview) == ["a", "b", "c"]


def test_tomorrow_preview_is_empty_when_the_next_day_is_outside_the_window() -> None:
    result = day(date(2026, 12, 6), events=events_of(event("e", "x", "2026-12-07T10:00:00+01:00")))
    assert result.in_window is True and result.tomorrow_preview == []


def test_sources_report_availability_freshness_and_time() -> None:
    result = day(
        tasks=tasks_of(task("t", "x", "2026-11-23"), stale=True),
        events=events_of(),
        weather=None,
    )
    assert result.sources["todoist"].available and result.sources["todoist"].stale
    assert result.sources["todoist"].as_of == AS_OF
    assert result.sources["gcal"].available and not result.sources["gcal"].stale
    assert not result.sources["weather"].available and result.sources["weather"].as_of is None


def test_weather_source_freshness_comes_from_the_observation() -> None:
    weather = WeatherResult(
        temperature_c=7.0, wind_kmh=18.0, weather_code=61, as_of=AS_OF, stale=True
    )
    result = day(date(2026, 11, 24), weather=weather)
    assert result.weather is None  # not shown on another day ...
    assert (
        result.sources["weather"].available and result.sources["weather"].stale
    )  # ... but still reported


@pytest.mark.parametrize("bad", ["not a date", "", "2026-13-40"])
def test_unreadable_items_are_skipped_not_fatal(bad: str) -> None:
    result = day(
        tasks=tasks_of(task("bad", "Broken", bad), task("ok", "Fine", "2026-11-23")),
        events=events_of(
            event("badev", "Broken", bad), event("okev", "Fine", "2026-11-23T21:00:00+01:00")
        ),
    )
    assert ids(result.items) == ["okev", "ok"]


def labelled(task_id: str, due: str | None, labels: list[str], priority: int = 1) -> TaskResult:
    return TaskResult(
        id=task_id, content=task_id, due=due, priority=priority, project_id="p", labels=labels
    )


def hidden_day(tasks: list[TaskResult], hidden: str = "gemt", target: date = TODAY):
    return build_day(target, NOW, CPH, tasks_of(*tasks), None, None, hidden_label=hidden)


def test_tasks_with_the_hidden_label_are_left_out_of_every_group() -> None:
    result = hidden_day(
        [
            labelled("overdue", "2026-11-20", ["gemt"]),
            labelled("timed", "2026-11-23T20:00:00Z", ["gemt"]),
            labelled("anytime", "2026-11-23", ["gemt"]),
            labelled("shown", "2026-11-23", ["home"]),
            labelled("tomorrow", "2026-11-24", ["gemt"]),
        ]
    )
    assert ids(result.items) == ["shown"]
    assert result.tomorrow_preview == []


def test_the_hidden_label_matches_exactly_but_ignores_case() -> None:
    result = hidden_day(
        [
            labelled("upper", "2026-11-23", ["Gemt"]),
            labelled("longer", "2026-11-23", ["gemt-ikke"]),
            labelled("shorter", "2026-11-23", ["gem"]),
            labelled("among", "2026-11-23", ["a", "GEMT"]),
        ]
    )
    assert sorted(ids(result.items)) == ["longer", "shorter"]


def test_a_blank_hidden_label_hides_nothing() -> None:
    result = hidden_day([labelled("t", "2026-11-23", ["gemt"])], hidden="")
    assert ids(result.items) == ["t"]


def test_hiding_does_not_touch_events() -> None:
    result = build_day(
        TODAY,
        NOW,
        CPH,
        tasks_of(labelled("h", "2026-11-23", ["gemt"])),
        events_of(event("e", "gemt", "2026-11-23T21:00:00+01:00")),
        None,
        hidden_label="gemt",
    )
    assert ids(result.items) == ["e"]
