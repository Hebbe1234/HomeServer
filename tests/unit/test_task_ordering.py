from datetime import UTC, datetime, timedelta

from homeserver.core.config import Settings
from homeserver.queries import get_tasks
from homeserver.sources.base import Record
from tests.helpers import FixedClock

OBSERVED = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


class StubRepo:
    def __init__(self, record: Record | None) -> None:
        self._record = record

    def latest_record(self, source: str, kind: str) -> Record | None:
        assert (source, kind) == ("todoist", "task_snapshot")
        return self._record


def _task(task_id: str, due: str | None, priority: int, content: str = "x") -> dict[str, object]:
    return {"id": task_id, "content": content, "due": due, "priority": priority, "project_id": "p"}


def _settings() -> Settings:
    return Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)


def test_none_when_no_snapshot() -> None:
    assert get_tasks(StubRepo(None), _settings(), FixedClock(OBSERVED)) is None  # type: ignore[arg-type]


def test_orders_by_due_then_priority_then_content_with_undated_last() -> None:
    tasks = [
        _task("nodue", None, 4),
        _task("late", "2026-11-25", 4),
        _task("soon-low", "2026-11-23", 1),
        _task("soon-high", "2026-11-23", 4),
        _task("soon-high-a", "2026-11-23", 4, content="a"),
        _task("soon-time", "2026-11-23T09:00:00Z", 4),
    ]
    record = Record("todoist", "task_snapshot", "x", {"tasks": tasks}, OBSERVED)

    result = get_tasks(StubRepo(record), _settings(), FixedClock(OBSERVED))  # type: ignore[arg-type]

    assert result is not None
    assert [t.id for t in result.tasks] == [
        "soon-high-a",
        "soon-high",
        "soon-time",
        "soon-low",
        "late",
        "nodue",
    ]


def test_stale_uses_todoist_max_age() -> None:
    record = Record("todoist", "task_snapshot", "x", {"tasks": []}, OBSERVED)
    settings = _settings()
    max_age = timedelta(minutes=settings.todoist_max_age_minutes)

    at_limit = get_tasks(StubRepo(record), settings, FixedClock(OBSERVED + max_age))  # type: ignore[arg-type]
    past = get_tasks(
        StubRepo(record),  # type: ignore[arg-type]
        settings,
        FixedClock(OBSERVED + max_age + timedelta(seconds=1)),
    )

    assert at_limit is not None and not at_limit.stale
    assert past is not None and past.stale
    assert past.as_of == OBSERVED


def test_snapshots_stored_before_labels_existed_still_load() -> None:
    record = Record("todoist", "task_snapshot", "x", {"tasks": [_task("1", None, 1)]}, OBSERVED)
    result = get_tasks(StubRepo(record), _settings(), FixedClock(OBSERVED))  # type: ignore[arg-type]

    assert result is not None
    assert result.tasks[0].labels == []


def test_labels_come_through_from_the_snapshot() -> None:
    stored = {**_task("1", None, 1), "labels": ["gemt"]}
    record = Record("todoist", "task_snapshot", "x", {"tasks": [stored]}, OBSERVED)
    result = get_tasks(StubRepo(record), _settings(), FixedClock(OBSERVED))  # type: ignore[arg-type]

    assert result is not None
    assert result.tasks[0].labels == ["gemt"]
