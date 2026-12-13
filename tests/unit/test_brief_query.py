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

    def list_records(self, source: str, kind: str, *a: Any, **k: Any) -> list[Record]:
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


def _storygraph_book(title: str, status: str, dates: str | None = None, pages: int = 300) -> Any:
    payload = {"title": title, "read_status": status, "pages": pages, "dates_read": dates}
    return payload


class _BookRepo(StubRepo):
    def __init__(self, records: dict[tuple[str, str], dict[str, Any]], books: list[Any]):
        super().__init__(records)
        self._books = books

    def list_records(self, source: str, kind: str, *a: Any, **k: Any) -> list[Record]:
        if (source, kind) != ("storygraph", "book"):
            return []
        return [Record(source, kind, str(i), b, NOW) for i, b in enumerate(self._books)]


def _renew_brief(loan: dict[str, Any], title: str = "Slow") -> BriefResult:
    finished = [
        _storygraph_book(f"B{i}", "read", f"2026/10/{i + 1:02d}-2026/10/{i + 11:02d}")
        for i in range(3)
    ]  # 30 pages/day
    books = [*finished, _storygraph_book(title, "to-read", pages=3000)]
    records = {
        ("library", "library_snapshot"): {
            "loans": [{"id": "l", "title": title, "due": "2026-11-30", **loan}],
            "reservations": [],
        }
    }
    return get_brief(_BookRepo(records, books), settings(), FixedClock(NOW))  # type: ignore[arg-type]


def test_brief_renew_line_for_behind_loan_that_can_be_renewed() -> None:
    brief = _renew_brief({"renewable": True})
    assert brief.library_renew == ["Slow is behind your reading pace; renew it by Mon."]


def test_brief_renew_line_silent_when_reserved_or_not_renewable() -> None:
    assert _renew_brief({"renewable": False}).library_renew == []
    assert _renew_brief({"renewal_reasons": ["deniedReserved"]}).library_renew == []


def test_brief_renew_line_silent_on_pace_and_unknown() -> None:
    assert _renew_brief({"renewable": True}, title="Slow").library_renew != []
    # no StoryGraph match for the title -> unknown verdict -> no line
    brief = get_brief(
        _BookRepo(
            {
                ("library", "library_snapshot"): {
                    "loans": [
                        {"id": "l", "title": "Ghost", "due": "2026-11-30", "renewable": True}
                    ],
                    "reservations": [],
                }
            },
            [_storygraph_book("B", "read", "2026/10/01-2026/10/11")],
        ),
        settings(),
        FixedClock(NOW),
    )  # type: ignore[arg-type]
    assert brief.library_renew == []
