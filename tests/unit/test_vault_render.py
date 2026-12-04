import os
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from homeserver.core.config import Settings
from homeserver.store.repo import Record
from homeserver.timeline import TimelineEvent
from homeserver.vault.render import (
    DayData,
    FilmEntry,
    MoodEntry,
    VaultSections,
    collect_day,
    render_day,
)

GOLDEN = Path(__file__).parent.parent / "fixtures" / "vault"
DAY = date(2026, 12, 1)
UTC_ = UTC


def at(h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, 1, h, m, tzinfo=UTC)


def ev(h: int, source: str, kind: str, title: str, summary: str) -> TimelineEvent:
    return TimelineEvent(at(h), source, kind, title, summary)


def full() -> DayData:
    # Deliberately shuffled: the renderer owns the ordering.
    return DayData(
        day=DAY,
        events=[
            ev(15, "todoist", "task_completed", "Pay rent", "completed"),
            ev(12, "calendar", "event", "Lunch with Anna", "12:00-13:00"),
            ev(0, "calendar", "event", "Anna's birthday", "all_day"),
            ev(7, "todoist", "task_completed", "Call  the\nplumber", "completed"),
            ev(18, "garmin", "activity", "Evening run", "running, 5.2 km, 31 min"),
            ev(0, "garmin", "daily_summary", "Daily summary", "8123 steps, resting HR 52"),
            ev(0, "library", "loan", "Piranesi", "borrowed"),
            ev(0, "weather", "weather_day", "Snow", "snow, high 0°C, low -3°C"),
        ],
        films=[FilmEntry("Heat", 1995, 4.5), FilmEntry("Alien", 1979, None, True)],
        sleep_hours=7.46,
        mood=MoodEntry(4, 3, "Good day"),
        brief="Tuesday, 3 events.\nSnow all day.",
        weekly_title="Week 49: the quiet one",
    )


def check(name: str, text: str | None) -> None:
    path = GOLDEN / name
    if os.environ.get("UPDATE_GOLDEN"):
        path.write_text(text or "")
    assert text == path.read_text()


def test_full_day_golden() -> None:
    check("full_day.md", render_day(full()))


def test_render_is_deterministic_and_order_independent() -> None:
    data = full()
    flipped = DayData(
        **{**data.__dict__, "events": list(reversed(data.events)), "films": data.films[::-1]}
    )
    assert render_day(data) == render_day(flipped) == render_day(data)


def test_empty_day_is_none() -> None:
    assert render_day(DayData(DAY)) is None


def test_day_with_only_ignored_events_is_none() -> None:
    data = DayData(DAY, events=[ev(0, "weather", "weather_day", "Snow", "snow")])
    assert render_day(data) is None


def test_weekly_title_alone_renders_minimal_note() -> None:
    check("weekly_only.md", render_day(DayData(DAY, weekly_title="Week 49")))


@pytest.mark.parametrize(
    ("toggle", "absent", "present"),
    [
        ("events", ["## Events", "Lunch with Anna"], ["## Tasks closed"]),
        ("tasks", ["## Tasks closed", "Pay rent"], ["## Events"]),
        ("media", ["## Films and books", "Heat", "Piranesi"], ["## Events"]),
        ("health", ["## Sleep and workouts", "Evening run", "7.5 h"], ["## Events"]),
        ("mood", ["## Mood", "Good day"], ["## Events"]),
        ("brief", ["## Brief", "Snow all day"], ["## Events"]),
        ("weekly", ["week:", "the quiet one"], ["## Events"]),
    ],
)
def test_each_toggle_removes_only_its_section(
    toggle: str, absent: list[str], present: list[str]
) -> None:
    text = render_day(full(), VaultSections(**{toggle: False}))
    assert text is not None
    for s in absent:
        assert s not in text
    for s in present:
        assert s in text
    check(f"without_{toggle}.md", text)


def test_all_sections_off_is_none() -> None:
    off = VaultSections(False, False, False, False, False, False, False)
    assert render_day(full(), off) is None


class FakeRepo:
    def __init__(self, records: list[Record]) -> None:
        self.records = records

    def list_records_between(
        self, source: str, kind: str, start: datetime, end: datetime
    ) -> list[Record]:
        return [
            r
            for r in self.records
            if r.source == source and r.kind == kind and start <= r.observed_at < end
        ]

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return [r for r in self.records if r.source == source and r.kind == kind]

    def latest_record(self, source: str, kind: str) -> Record | None:
        return None


class FakeClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 2, 6, 0, tzinfo=UTC)


def test_collect_day_gathers_films_sleep_mood_and_timeline() -> None:
    noon = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    repo = FakeRepo(
        [
            Record(
                "letterboxd",
                "film_watch",
                "g1",
                {"title": "Heat", "year": 1995, "rating": 4.5},
                noon,
            ),
            Record("garmin", "daily_summary", "2026-12-01", {"sleep_seconds": 27000}, noon),
            Record("garmin", "daily_summary", "2026-11-30", {"sleep_seconds": 3600}, noon),
            Record(
                "checkin", "checkin", "2026-12-01", {"mood": 4, "energy": 2, "note": "ok"}, noon
            ),
            Record("checkin", "checkin", "2026-11-30", {"mood": 1, "energy": 1}, noon),
            Record(
                "garmin",
                "activity",
                "a1",
                {"name": "Run", "type": "running", "distance_m": 5000, "duration_s": 1800},
                noon,
            ),
        ]
    )
    s = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0, timezone="UTC")
    data = collect_day(repo, s, FakeClock(), DAY, brief="b", weekly_title="w")  # type: ignore[arg-type]
    assert data.films == [FilmEntry("Heat", 1995, 4.5, False)]
    assert data.sleep_hours == 7.5
    assert data.mood == MoodEntry(4, 2, "ok")
    assert [e.title for e in data.events] == ["Run"]
    assert (data.brief, data.weekly_title) == ("b", "w")
