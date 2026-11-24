from datetime import UTC, date, datetime, timedelta

from homeserver.core.config import Settings
from homeserver.queries import DayCompletions, get_completion_history
from homeserver.sources.base import Record
from tests.helpers import FixedClock


class ListRepo:
    def __init__(self, records: dict[str, list[Record]]) -> None:
        self._records = records

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        found = self._records.get(kind, [])
        return [r for r in found if since is None or r.observed_at >= since]


SETTINGS = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)  # 13:00 in Copenhagen


def _event(task_id: str, at: datetime, project: str = "p") -> Record:
    return Record(
        "todoist",
        "task_completed",
        f"{task_id}@{at.isoformat()}",
        {"id": task_id, "project_id": project},
        at,
    )


def _snapshot(at: datetime, *tasks: tuple[str, str]) -> Record:
    payload = {"tasks": [{"id": i, "content": "x", "project_id": p} for i, p in tasks]}
    return Record("todoist", "task_snapshot", at.isoformat(), payload, at)


def _history(
    *, events: list[Record] | None = None, snaps: list[Record] | None = None, days: int = 3
) -> list[DayCompletions]:
    repo = ListRepo({"task_completed": events or [], "task_snapshot": snaps or []})
    return get_completion_history(repo, SETTINGS, FixedClock(NOW), days)  # type: ignore[arg-type]


def test_window_has_one_entry_per_day_newest_first_with_zeros() -> None:
    result = _history(days=3)

    assert [d.day for d in result] == [date(2026, 11, 22), date(2026, 11, 21), date(2026, 11, 20)]
    assert all(d.count == 0 and d.by_project == {} for d in result)


def test_groups_by_day_and_project() -> None:
    events = [
        _event("1", NOW - timedelta(hours=1), "a"),
        _event("2", NOW - timedelta(hours=2), "a"),
        _event("3", NOW - timedelta(hours=3), "b"),
        _event("4", NOW - timedelta(days=1), "a"),
    ]

    today, yesterday, earlier = _history(events=events)

    assert (today.count, today.by_project) == (3, {"a": 2, "b": 1})
    assert (yesterday.count, yesterday.by_project) == (1, {"a": 1})
    assert earlier.count == 0


def test_midnight_boundary_uses_copenhagen_day() -> None:
    # 22:59 UTC on the 20th is 23:59 local (20th); 23:00 UTC is 00:00 local on the 21st.
    events = [
        _event("1", datetime(2026, 11, 20, 22, 59, tzinfo=UTC)),
        _event("2", datetime(2026, 11, 20, 23, 0, tzinfo=UTC)),
    ]

    today, d21, d20 = _history(events=events)

    assert (d20.count, d21.count, today.count) == (1, 1, 0)


def test_midnight_boundary_in_summer_time() -> None:
    now = datetime(2026, 7, 2, 12, 0, tzinfo=UTC)
    events = [
        _event("1", datetime(2026, 6, 30, 21, 59, tzinfo=UTC)),  # 23:59 CEST on the 30th
        _event("2", datetime(2026, 6, 30, 22, 0, tzinfo=UTC)),  # 00:00 CEST on the 1st
    ]
    repo = ListRepo({"task_completed": events})

    _, d1, d30 = get_completion_history(repo, SETTINGS, FixedClock(now), 3)  # type: ignore[arg-type]

    assert (d30.day, d30.count, d1.count) == (date(2026, 6, 30), 1, 1)


def test_derived_completion_counts() -> None:
    t = NOW - timedelta(hours=5)
    snaps = [_snapshot(t, ("1", "a"), ("2", "a")), _snapshot(t + timedelta(minutes=15), ("2", "a"))]

    today = _history(snaps=snaps)[0]

    assert (today.count, today.by_project) == (1, {"a": 1})


def test_explicit_and_derived_for_same_task_count_once() -> None:
    t = NOW - timedelta(hours=5)
    snaps = [_snapshot(t, ("1", "a")), _snapshot(t + timedelta(minutes=15), ("2", "b"))]
    explicit = _event("1", t + timedelta(minutes=9), "a")

    today = _history(events=[explicit], snaps=snaps)[0]

    assert (today.count, today.by_project) == (1, {"a": 1})


def test_explicit_event_wins_over_derived_project() -> None:
    t = NOW - timedelta(hours=5)
    snaps = [_snapshot(t, ("1", "derived")), _snapshot(t + timedelta(minutes=15))]
    explicit = _event("1", t + timedelta(minutes=10), "explicit")

    today = _history(events=[explicit], snaps=snaps)[0]

    assert today.by_project == {"explicit": 1}


def test_same_task_more_than_ten_minutes_apart_counts_twice() -> None:
    t = NOW - timedelta(hours=5)
    snaps = [_snapshot(t, ("1", "a")), _snapshot(t + timedelta(minutes=15))]
    explicit = _event("1", t + timedelta(minutes=26), "a")

    assert _history(events=[explicit], snaps=snaps)[0].count == 2


def test_derivation_sees_snapshot_just_before_the_window() -> None:
    before = datetime(2026, 11, 19, 23, 0, tzinfo=UTC)  # outside a 3-day window (starts the 20th)
    snaps = [_snapshot(before, ("1", "a")), _snapshot(before + timedelta(hours=14))]

    result = _history(snaps=snaps)

    assert [d.count for d in result] == [0, 0, 1]


def test_events_outside_window_are_ignored() -> None:
    old = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)

    assert sum(d.count for d in _history(events=[_event("1", old)])) == 0
