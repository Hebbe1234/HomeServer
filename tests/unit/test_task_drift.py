from datetime import UTC, datetime, timedelta

from homeserver.core.config import Settings
from homeserver.queries import get_task_drift
from homeserver.sources.base import Record
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)
SETTINGS = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)


class ListRepo:
    def __init__(self, records: list[Record]) -> None:
        self._records = records

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return self._records


def _t(task_id: str, due: str | None, **extra: object) -> dict[str, object]:
    return {"id": task_id, "content": f"task {task_id}", "due": due, "project_id": "p", **extra}


def _history(*snapshots: list[dict[str, object]]):
    records = [
        Record("todoist", "task_snapshot", str(n), {"tasks": tasks}, T0 + timedelta(days=n))
        for n, tasks in enumerate(snapshots)
    ]
    clock = FixedClock(records[-1].observed_at)
    result = get_task_drift(ListRepo(records), SETTINGS, clock)  # type: ignore[arg-type]
    assert result is not None
    return result


def _moves(result, task_id: str) -> int:
    return next(t.postponements for t in result.tasks if t.id == task_id)


def test_no_snapshots_is_none() -> None:
    assert get_task_drift(ListRepo([]), SETTINGS, FixedClock(T0)) is None  # type: ignore[arg-type]


def test_counts_each_later_move() -> None:
    result = _history(
        [_t("a", "2026-11-02")],
        [_t("a", "2026-11-05")],
        [_t("a", "2026-11-05")],
        [_t("a", "2026-11-12")],
    )
    assert _moves(result, "a") == 2
    assert result.tasks[0].first_seen == T0


def test_move_earlier_is_not_counted() -> None:
    result = _history([_t("a", "2026-11-09")], [_t("a", "2026-11-05")], [_t("a", "2026-11-07")])
    assert _moves(result, "a") == 1  # 05 -> 07 only


def test_same_day_time_change_is_not_counted() -> None:
    result = _history([_t("a", "2026-11-05T09:00:00Z")], [_t("a", "2026-11-05T17:00:00Z")])
    assert _moves(result, "a") == 0


def test_gaining_or_losing_a_date_is_not_counted() -> None:
    result = _history([_t("a", None)], [_t("a", "2026-11-05")], [_t("a", None)])
    assert _moves(result, "a") == 0


def test_recurring_tasks_are_ignored() -> None:
    result = _history(
        [_t("r", "2026-11-02", recurring=True)], [_t("r", "2026-11-09", recurring=True)]
    )
    assert result.tasks == []


def test_completed_or_removed_tasks_are_not_listed() -> None:
    result = _history(
        [_t("gone", "2026-11-02"), _t("kept", "2026-11-02")],
        [_t("gone", "2026-11-03"), _t("kept", "2026-11-03")],
        [_t("kept", "2026-11-04")],
    )
    assert [t.id for t in result.tasks] == ["kept"]


def test_most_postponed_first_and_rates() -> None:
    result = _history(
        [_t("a", "2026-11-01", labels=["x"]), _t("b", "2026-11-01", project_id="q")],
        [_t("a", "2026-11-02", labels=["x"]), _t("b", "2026-11-02", project_id="q")],
        [_t("a", "2026-11-03", labels=["x"]), _t("b", "2026-11-02", project_id="q")],
    )
    assert [t.id for t in result.tasks] == ["a", "b"]
    assert [(r.key, r.tasks, r.postponements, r.rate) for r in result.by_project] == [
        ("p", 1, 2, 2.0),
        ("q", 1, 1, 1.0),
    ]
    assert [(r.key, r.rate) for r in result.by_label] == [("x", 2.0)]


def test_hidden_label_tasks_are_left_out_everywhere() -> None:
    result = _history(
        [_t("a", "2026-11-02", labels=["gemt"]), _t("b", "2026-11-02", labels=["x"])],
        [_t("a", "2026-11-03", labels=["gemt"]), _t("b", "2026-11-03", labels=["x"])],
    )

    assert [t.id for t in result.tasks] == ["b"]
    assert [r.key for r in result.by_label] == ["x"]
