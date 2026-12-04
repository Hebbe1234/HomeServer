"""Plain-text life: render one local day as a markdown note from the lifelog timeline.

`render_day` is pure and deterministic (no clock, no I/O); `collect_day` gathers its input from
the store. Titles and short summaries only, never raw payloads. Each section has a privacy toggle.
"""

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import CHECKIN_SOURCE, _day_bounds
from homeserver.store.repo import Repository
from homeserver.timeline import TimelineEvent, get_timeline

SECTIONS = ("events", "tasks", "media", "health", "mood", "brief", "weekly")


@dataclass(frozen=True)
class VaultSections:
    """Which sections may appear in a note; a disabled section is absent, never empty."""

    events: bool = True
    tasks: bool = True
    media: bool = True  # films and books
    health: bool = True  # sleep and workouts
    mood: bool = True
    brief: bool = True
    weekly: bool = True


@dataclass(frozen=True)
class FilmEntry:
    title: str
    year: int | None = None
    rating: float | None = None
    rewatch: bool = False


@dataclass(frozen=True)
class MoodEntry:
    mood: int
    energy: int
    note: str | None = None


@dataclass(frozen=True)
class DayData:
    day: date
    events: list[TimelineEvent] = field(default_factory=list)
    films: list[FilmEntry] = field(default_factory=list)
    sleep_hours: float | None = None
    mood: MoodEntry | None = None
    brief: str | None = None
    weekly_title: str | None = None


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _sorted(events: list[TimelineEvent], source: str) -> list[TimelineEvent]:
    return sorted(
        (e for e in events if e.source == source), key=lambda e: (e.time, e.kind, e.title)
    )


def _event_lines(events: list[TimelineEvent]) -> list[str]:
    lines = []
    for e in _sorted(events, "calendar"):
        when = "all day" if e.summary == "all_day" else e.summary
        lines.append(f"- {when} {_one_line(e.title)}")
    return lines


def _task_lines(events: list[TimelineEvent]) -> list[str]:
    return [f"- [x] {_one_line(e.title)}" for e in _sorted(events, "todoist")]


def _media_lines(data: DayData) -> list[str]:
    films = sorted(data.films, key=lambda f: (f.title, f.year or 0))
    lines = []
    for f in films:
        text = f"- Film: {_one_line(f.title)}" + (f" ({f.year})" if f.year else "")
        if f.rating is not None:
            text += f", rated {f.rating:g}"
        lines.append(text + (", rewatch" if f.rewatch else ""))
    lines += [f"- Book {e.summary}: {_one_line(e.title)}" for e in _sorted(data.events, "library")]
    return lines


def _health_lines(data: DayData) -> list[str]:
    lines = []
    if data.sleep_hours is not None:
        lines.append(f"- Sleep: {data.sleep_hours:.1f} h")
    for e in _sorted(data.events, "garmin"):
        if e.kind == "daily_summary":
            lines.append(f"- {e.summary}")
        else:
            lines.append(f"- Workout: {_one_line(e.title)} ({e.summary})")
    return lines


def _mood_lines(mood: MoodEntry) -> list[str]:
    lines = [f"- Mood {mood.mood}/5, energy {mood.energy}/5"]
    if mood.note:
        lines.append(f"- Note: {_one_line(mood.note)}")
    return lines


def render_day(data: DayData, sections: VaultSections | None = None) -> str | None:
    """The markdown note of `data.day`, or None when no enabled section has content."""
    on = sections or VaultSections()
    blocks: list[tuple[str, list[str]]] = []
    if on.events:
        blocks.append(("Events", _event_lines(data.events)))
    if on.tasks:
        blocks.append(("Tasks closed", _task_lines(data.events)))
    if on.media:
        blocks.append(("Films and books", _media_lines(data)))
    if on.health:
        blocks.append(("Sleep and workouts", _health_lines(data)))
    if on.mood and data.mood is not None:
        blocks.append(("Mood", _mood_lines(data.mood)))
    if on.brief and data.brief and data.brief.strip():
        blocks.append(("Brief", [line.rstrip() for line in data.brief.strip().splitlines()]))
    blocks = [(title, lines) for title, lines in blocks if lines]
    weekly = data.weekly_title.strip() if on.weekly and data.weekly_title else None
    if not blocks and not weekly:
        return None
    head = ["---", f"date: {data.day.isoformat()}", f"weekday: {data.day:%A}"]
    if weekly:
        head.append(f"week: {json.dumps(_one_line(weekly), ensure_ascii=False)}")
    head += ["---", "", f"# {data.day.isoformat()}"]
    out = ["\n".join(head)]
    for title, lines in blocks:
        out.append(f"## {title}\n\n" + "\n".join(lines))
    return "\n\n".join(out) + "\n"


def collect_day(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    day: date,
    brief: str | None = None,
    weekly_title: str | None = None,
) -> DayData:
    """Gather the stored data of one local day; the brief and weekly title come from the caller."""
    tz = ZoneInfo(settings.timezone)
    lo, hi = _day_bounds(day, tz)
    events = get_timeline(
        repo, settings, clock, day, day, ["calendar", "todoist", "garmin", "library"]
    )
    films = [
        FilmEntry(
            title=str(r.payload["title"]),
            year=r.payload.get("year"),
            rating=float(r.payload["rating"]) if r.payload.get("rating") is not None else None,
            rewatch=bool(r.payload.get("rewatch", False)),
        )
        for r in repo.list_records_between("letterboxd", "film_watch", lo, hi)
    ]
    sleep_hours = None
    for r in repo.list_records_between("garmin", "daily_summary", lo - timedelta(days=1), hi):
        secs = r.payload.get("sleep_seconds")
        if r.external_id == day.isoformat() and isinstance(secs, int | float):
            sleep_hours = round(secs / 3600, 1)
    mood = None
    for r in repo.list_records(CHECKIN_SOURCE, "checkin"):
        if r.external_id == day.isoformat():
            mood = MoodEntry(
                int(r.payload["mood"]), int(r.payload["energy"]), r.payload.get("note")
            )
    return DayData(day, events, films, sleep_hours, mood, brief, weekly_title)


__all__ = [
    "SECTIONS",
    "DayData",
    "FilmEntry",
    "MoodEntry",
    "VaultSections",
    "collect_day",
    "render_day",
]
