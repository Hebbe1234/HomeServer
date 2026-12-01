from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from homeserver.core.config import Settings
from homeserver.queries import get_triage, triage_shortcuts
from homeserver.sources.base import Record
from tests.helpers import FixedClock


class Repo:
    def __init__(self, tasks: list[dict[str, Any]] | None, events: list[dict[str, Any]]) -> None:
        self._records: dict[str, Record] = {}
        if tasks is not None:
            self._records["task_snapshot"] = Record(
                "todoist", "task_snapshot", "s", {"tasks": tasks}, NOW - timedelta(minutes=1)
            )
        if events:
            self._records["event_snapshot"] = Record(
                "gcal", "event_snapshot", "e", {"events": events}, NOW
            )

    def latest_record(self, source: str, kind: str) -> Record | None:
        return self._records.get(kind)


SETTINGS = Settings(
    database_url="postgresql://x", home_lat=1.0, home_lon=2.0, todoist_hidden_label="gemt"
)
NOW = datetime(2026, 11, 25, 17, 0, tzinfo=UTC)  # Wednesday 18:00 in Copenhagen


def _t(task_id: str, due: str | None, priority: int = 1, **extra: Any) -> dict[str, Any]:
    return {
        "id": task_id,
        "content": f"task {task_id}",
        "due": due,
        "priority": priority,
        "project_id": "p",
        **extra,
    }


def _ev(start: str, end: str, all_day: bool = False) -> dict[str, Any]:
    return {"id": start, "summary": "x", "start": start, "end": end, "all_day": all_day}


def _run(tasks: list[dict[str, Any]] | None, events: list[dict[str, Any]] | None = None) -> Any:
    return get_triage(Repo(tasks, events or []), SETTINGS, FixedClock(NOW))  # type: ignore[arg-type]


def test_none_without_snapshot() -> None:
    assert _run(None) is None


def test_lists_overdue_and_today_only() -> None:
    result = _run(
        [
            _t("over", "2026-11-20"),
            _t("today", "2026-11-25"),
            _t("timed", "2026-11-25T09:00:00"),
            _t("future", "2026-11-26"),
            _t("undated", None),
            _t("hid", "2026-11-25", labels=["Gemt"]),
            _t("rec", "2026-11-25", recurring=True),
        ]
    )

    assert sorted(t.id for t in result.tasks) == ["over", "timed", "today"]


def test_orders_by_priority_then_oldest() -> None:
    result = _run(
        [
            _t("a", "2026-11-25", 1),
            _t("b", "2026-11-24", 1),
            _t("c", "2026-11-25", 3),
            _t("d", "2026-11-20", 3),
        ]
    )

    assert [t.id for t in result.tasks] == ["d", "c", "b", "a"]


def test_load_covers_next_seven_days_with_tasks_and_hours() -> None:
    result = _run(
        [_t("x", "2026-11-26"), _t("y", "2026-11-26"), _t("h", "2026-11-26", labels=["gemt"])],
        [
            _ev("2026-11-26T10:00:00+01:00", "2026-11-26T11:30:00+01:00"),
            _ev("2026-11-26", "2026-11-27", all_day=True),
            # crosses local midnight 27 -> 28: 1 h on each side
            _ev("2026-11-27T23:00:00+01:00", "2026-11-28T01:00:00+01:00"),
            _ev("2026-11-25T08:00:00+01:00", "2026-11-25T09:00:00+01:00"),  # today: not listed
        ],
    )

    assert [d.day for d in result.load] == [date(2026, 11, 26) + timedelta(i) for i in range(7)]
    assert (result.load[0].event_hours, result.load[0].task_count) == (1.5, 2)
    assert result.load[1].event_hours == 1.0
    assert result.load[2].event_hours == 1.0


def test_suggests_lightest_day_never_today() -> None:
    events = [
        _ev(f"2026-11-{d}T10:00:00+01:00", f"2026-11-{d}T14:00:00+01:00") for d in range(26, 31)
    ]
    result = _run([_t("o", "2026-11-25")], events)
    # 26..30 busy (4 h); Dec 1 and Dec 2 are free, the earlier wins
    assert result.tasks[0].suggested == date(2026, 12, 1)


def test_tie_breaks_to_earliest() -> None:
    result = _run([_t("o", "2026-11-25")])
    assert result.tasks[0].suggested == date(2026, 11, 26)


@pytest.mark.parametrize(
    ("today", "weekend", "next_week"),
    [
        (date(2026, 11, 23), date(2026, 11, 28), date(2026, 11, 30)),  # Monday
        (date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 30)),  # Friday
        (date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30)),  # Saturday
        (date(2026, 11, 29), date(2026, 12, 5), date(2026, 11, 30)),  # Sunday
    ],
)
def test_shortcuts_across_week_boundary(today: date, weekend: date, next_week: date) -> None:
    s = triage_shortcuts(today)
    assert (s.tomorrow, s.weekend, s.next_week) == (today + timedelta(1), weekend, next_week)


def test_uses_local_day_near_midnight() -> None:
    late = datetime(2026, 11, 25, 23, 30, tzinfo=UTC)  # already Thursday 00:30 locally
    result = get_triage(Repo([_t("o", "2026-11-26")], []), SETTINGS, FixedClock(late))  # type: ignore[arg-type]
    assert result.load[0].day == date(2026, 11, 27)
    assert [t.id for t in result.tasks] == ["o"]


def test_trigger_time_comes_from_settings() -> None:
    assert _run([_t("o", "2026-11-20")]).trigger_time == "16:30"


def test_tomorrow_first_is_the_earliest_timed_event_tomorrow() -> None:
    events = [
        _ev("2026-11-26T14:00:00+01:00", "2026-11-26T15:00:00+01:00"),
        {**_ev("2026-11-26T09:30:00+01:00", "2026-11-26T10:00:00+01:00"), "summary": "Standup"},
        _ev("2026-11-26", "2026-11-27", all_day=True),
        _ev("2026-11-27T08:00:00+01:00", "2026-11-27T09:00:00+01:00"),
        _ev("2026-11-25T20:00:00+01:00", "2026-11-25T21:00:00+01:00"),
    ]
    first = _run([_t("o", "2026-11-20")], events).tomorrow_first
    assert first is not None
    assert (first.summary, first.start) == ("Standup", "09:30")


def test_tomorrow_first_is_none_without_a_timed_event_tomorrow() -> None:
    events = [_ev("2026-11-26", "2026-11-27", all_day=True)]
    assert _run([_t("o", "2026-11-20")], events).tomorrow_first is None
    assert _run([_t("o", "2026-11-20")]).tomorrow_first is None
