from datetime import UTC, date, datetime, timedelta
from typing import Any

from homeserver.core.config import Settings
from homeserver.queries import BriefResult, get_brief
from homeserver.sources.base import Record
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 23, 11, 0, tzinfo=UTC)  # 12:00 in Copenhagen


class StubRepo:
    def __init__(self, records: dict[tuple[str, str], dict[str, Any]], observed: datetime = NOW):
        self._records = records
        self._observed = observed

    def latest_record(self, source: str, kind: str) -> Record | None:
        payload = self._records.get((source, kind))
        if payload is None:
            return None
        return Record(source, kind, "x", payload, self._observed)

    def list_records_between(
        self, source: str, kind: str, start: datetime, end: datetime
    ) -> list[Record]:
        return []

    def list_people(self) -> list[Any]:
        return []


def settings() -> Settings:
    return Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)


def run(records: dict[tuple[str, str], dict[str, Any]], observed: datetime = NOW) -> BriefResult:
    return get_brief(StubRepo(records, observed), settings(), FixedClock(NOW))  # type: ignore[arg-type]


def task(id: str, content: str, due: str | None, labels: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": id,
        "content": content,
        "due": due,
        "priority": 1,
        "project_id": "p",
        "labels": labels or [],
    }


WEATHER = {("weather", "current"): {"temperature_c": 8.4, "wind_kmh": 3.0, "weather_code": 61}}
EVENTS = {
    ("gcal", "event_snapshot"): {
        "events": [
            {
                "id": "e1",
                "summary": "Standup",
                "start": "2026-11-23T09:00:00+01:00",
                "end": "2026-11-23T09:30:00+01:00",
                "all_day": False,
            },
            {
                "id": "e2",
                "summary": "Holiday",
                "start": "2026-11-23",
                "end": "2026-11-24",
                "all_day": True,
            },
        ]
    }
}
TASKS = {
    ("todoist", "task_snapshot"): {
        "tasks": [
            task("t1", "Buy milk", "2026-11-23"),
            task("t2", "Call bank", "2026-11-23T15:00:00"),
            task("t3", "Old thing", "2026-11-20"),
            task("t4", "Secret", "2026-11-23", labels=["gemt"]),
            task("t5", "Later", "2026-11-25"),
        ]
    }
}
LIBRARY = {
    ("library", "library_snapshot"): {
        "loans": [
            {"id": "l1", "title": "Soon", "due": "2026-11-25"},
            {"id": "l2", "title": "Far", "due": "2026-12-20"},
        ],
        "reservations": [],
    }
}


def test_full_data() -> None:
    brief = run({**WEATHER, **EVENTS, **TASKS, **LIBRARY})

    assert brief.date == date(2026, 11, 23)
    assert brief.weather is not None
    assert (brief.weather.temperature_c, brief.weather.weather_code) == (8.4, 61)
    assert [(e.time, e.title) for e in brief.events] == [(None, "Holiday"), ("09:00", "Standup")]
    assert [t.title for t in brief.tasks_due] == ["Call bank", "Buy milk"]
    assert brief.tasks_overdue_count == 1
    assert [(x.title, x.due, x.days_left) for x in brief.library_due_soon] == [
        ("Soon", date(2026, 11, 25), 2)
    ]
    assert brief.sections_missing == []


def test_hidden_task_excluded() -> None:
    brief = run({**TASKS})

    assert "Secret" not in [t.title for t in brief.tasks_due]


def test_only_weather() -> None:
    brief = run({**WEATHER})

    assert brief.weather is not None
    assert brief.events == []
    assert brief.tasks_due == []
    assert brief.library_due_soon == []
    assert brief.sections_missing == ["todoist", "gcal", "library"]


def test_nothing_at_all() -> None:
    brief = run({})

    assert brief.weather is None
    assert brief.events == []
    assert brief.tasks_overdue_count == 0
    assert brief.sections_missing == ["weather", "todoist", "gcal", "library"]


def test_stale_tasks_are_still_used_but_reported_missing() -> None:
    brief = run({**WEATHER, **EVENTS, **TASKS, **LIBRARY}, NOW - timedelta(hours=3))

    assert brief.tasks_overdue_count == 1
    assert "todoist" in brief.sections_missing
    assert "weather" in brief.sections_missing
    assert "library" not in brief.sections_missing  # library may be up to a day old
