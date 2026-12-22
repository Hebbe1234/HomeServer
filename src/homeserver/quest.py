"""Quest picker: find free slots and propose one 'side quest' plus an alternative.

Pure logic, no I/O. Everything depends only on the arguments (including `now`), so a fixed clock
gives a fixed answer.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from homeserver.queries import TasteProfile
from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.seen import normalize_title

# Indoor culture is on by default; outdoor kinds must be listed in `kinds` and need decent weather.
QUEST_KINDS = ("film", "exhibition", "concert", "theatre")
OUTDOOR_KINDS = ("festival", "market", "sport")

EVENING = (time(18), time(22))  # weekdays
WEEKEND_AFTERNOON = (time(12), time(18))  # Saturday and Sunday
MIN_SLOT = timedelta(hours=1)
TASK_BLOCK = timedelta(hours=1)  # a timed Todoist task blocks this long
DEFAULT_TZ = ZoneInfo("Europe/Copenhagen")

RAIN_MM = 1.0  # at or above this the slot's day counts as wet
TOO_COLD_C = 0.0


class _CalendarEvent(Protocol):
    @property
    def start(self) -> str:  # ISO datetime, or ISO date for all-day events
        ...

    @property
    def end(self) -> str: ...

    @property
    def all_day(self) -> bool: ...


class _Task(Protocol):
    @property
    def due(self) -> str | None:  # ISO date or datetime
        ...


@dataclass(frozen=True)
class Slot:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class DayForecast:
    temperature_c: float
    precipitation_mm: float = 0.0

    @property
    def wet(self) -> bool:
        return self.precipitation_mm >= RAIN_MM


@dataclass(frozen=True)
class PastQuest:
    kind: str
    venue: str


@dataclass(frozen=True)
class Quest:
    event: Event
    slot: Slot
    score: float
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class QuestPicks:
    pick: Quest
    alternative: Quest | None


def parse_iso(value: str, tz: ZoneInfo) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt


def _busy(
    events: Iterable[_CalendarEvent], tasks: Iterable[_Task], tz: ZoneInfo
) -> list[tuple[datetime, datetime]]:
    out: list[tuple[datetime, datetime]] = []
    for ev in events:
        if ev.all_day:
            continue
        out.append((parse_iso(ev.start, tz), parse_iso(ev.end, tz)))
    for task in tasks:
        if task.due and "T" in task.due:
            start = parse_iso(task.due, tz)
            out.append((start, start + TASK_BLOCK))
    out.sort()
    merged: list[tuple[datetime, datetime]] = []
    for start, end in out:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def free_slots(
    events: Sequence[_CalendarEvent],
    tasks: Sequence[_Task],
    now: datetime,
    days: int = 7,
    tz: ZoneInfo = DEFAULT_TZ,
) -> list[Slot]:
    """Free windows in the next `days` days: evenings 18-22, weekend afternoons 12-18.

    Timed calendar events and timed tasks block time (overlaps are merged); all-day events do
    not. Windows are clipped to `now`, and anything shorter than an hour is dropped.
    """
    busy = _busy(events, tasks, tz)
    today = now.astimezone(tz).date()
    slots: list[Slot] = []
    for offset in range(days):
        day: date = today + timedelta(days=offset)
        open_t, close_t = WEEKEND_AFTERNOON if day.weekday() >= 5 else EVENING
        start = max(datetime.combine(day, open_t, tz), now.astimezone(tz))
        end = datetime.combine(day, close_t, tz)
        cursor = start
        for b_start, b_end in busy:
            if b_end <= cursor or b_start >= end:
                continue
            if b_start > cursor:
                slots.append(Slot(cursor, b_start))
            cursor = max(cursor, b_end)
        if cursor < end:
            slots.append(Slot(cursor, end))
    return [s for s in slots if s.end - s.start >= MIN_SLOT]


def _weather_ok(kind: str, forecast: DayForecast | None) -> bool:
    if kind not in OUTDOOR_KINDS:
        return True
    return forecast is not None and not forecast.wet and forecast.temperature_c > TOO_COLD_C


def _weather_phrase(forecast: DayForecast) -> str:
    sky = "rainy" if forecast.wet else "dry"
    return f"{sky} and {round(forecast.temperature_c)} degrees"


def _taste(event: Event, taste: TasteProfile | None) -> tuple[float, str | None]:
    if taste is None or event.kind != "film" or taste.kind != "film":
        return 0.0, None
    title = normalize_title(event.title)
    for t in taste.disliked:
        if normalize_title(t.title) == title:
            return -3.0, "you rated it low before"
    for t in taste.favourites:
        if normalize_title(t.title) == title:
            return 3.0, f"you rated {t.title} {t.rating:g} stars" if t.rating else "a favourite"
    if taste.favourites:
        return 1.0, f"you rated {len(taste.favourites)} films above 4 stars"
    return 0.0, None


def _variety(event: Event, history: Sequence[PastQuest]) -> tuple[float, str | None]:
    if not history:
        return 0.0, None
    last = history[-1]
    if _norm_eq(last.venue, event.venue):
        return -3.0, f"same venue as last time ({event.venue})"
    if last.kind == event.kind:
        return -1.0, f"another {event.kind} in a row"
    return 0.5, f"a change from {last.kind}"


def _kind_bonus(event: Event, kind_bonus: Mapping[str, float] | None) -> tuple[float, str | None]:
    delta = (kind_bonus or {}).get(event.kind, 0.0)
    if delta > 0:
        return delta, f"you enjoyed {event.kind} evenings before"
    if delta < 0:
        return delta, f"{event.kind} evenings did not land before"
    return 0.0, None


def _norm_eq(a: str, b: str) -> bool:
    return normalize_title(a) == normalize_title(b)


def _score(
    event: Event,
    slot: Slot,
    taste: TasteProfile | None,
    forecast: dict[date, DayForecast],
    history: Sequence[PastQuest],
    tz: ZoneInfo,
    kind_bonus: Mapping[str, float] | None = None,
) -> Quest:
    score = 1.0
    reasons: list[str] = []
    for delta, reason in (
        _taste(event, taste),
        _variety(event, history),
        _kind_bonus(event, kind_bonus),
    ):
        score += delta
        if reason:
            reasons.append(reason)
    if event.price is not None:
        score += 0.5 if event.price <= 100 else -0.5 if event.price > 300 else 0.0
        reasons.append("free" if event.price == 0 else f"from {event.price:g} kr")
    distance = event.extra.get("distance_km")
    if isinstance(distance, int | float):
        score += 0.5 if distance <= 3 else -0.5 if distance > 15 else 0.0
    day_forecast = forecast.get(event.start.astimezone(tz).date())
    if day_forecast is not None:
        reasons.insert(0, _weather_phrase(day_forecast))
        if event.kind in OUTDOOR_KINDS:
            score += 1.0
    return Quest(event, slot, round(score, 4), tuple(reasons))


def rank_quests(
    slots: Sequence[Slot],
    whats_on_events: Iterable[Event],
    taste: TasteProfile | None,
    forecast: dict[date, DayForecast],
    history: Sequence[PastQuest],
    kinds: Sequence[str] = QUEST_KINDS,
    tz: ZoneInfo = DEFAULT_TZ,
    done_titles: Iterable[str] = (),
    kind_bonus: Mapping[str, float] | None = None,
) -> list[Quest]:
    """Every candidate quest, best first.

    An event is a candidate when it starts inside a free slot and its kind is enabled. Outdoor
    kinds additionally need a dry, non-freezing forecast for that day. `history` is oldest
    first. Ties break on start time then title so the result is stable. Events whose title matches
    `done_titles` (things already done) are never candidates.
    """
    quests: list[Quest] = []
    done = {normalize_title(t) for t in done_titles}
    for event in whats_on_events:
        if event.kind not in kinds or normalize_title(event.title) in done:
            continue
        slot = next((s for s in slots if s.start <= event.start < s.end), None)
        if slot is None:
            continue
        day_forecast = forecast.get(event.start.astimezone(tz).date())
        if not _weather_ok(event.kind, day_forecast):
            continue
        quests.append(_score(event, slot, taste, forecast, history, tz, kind_bonus))
    quests.sort(key=lambda q: (-q.score, q.event.start.astimezone(UTC), q.event.title))
    return quests


def pick_quests(
    slots: Sequence[Slot],
    whats_on_events: Iterable[Event],
    taste: TasteProfile | None,
    forecast: dict[date, DayForecast],
    history: Sequence[PastQuest],
    kinds: Sequence[str] = QUEST_KINDS,
    tz: ZoneInfo = DEFAULT_TZ,
    done_titles: Iterable[str] = (),
) -> QuestPicks | None:
    """One pick and one alternative with reasons, or None when nothing fits (see `rank_quests`)."""
    quests = rank_quests(slots, whats_on_events, taste, forecast, history, kinds, tz, done_titles)
    if not quests:
        return None
    pick = quests[0]
    same = (pick.event.kind, pick.event.venue)
    rest = quests[1:]
    # Prefer an alternative that differs in kind or venue; else just the runner-up.
    alternative = next((q for q in rest if (q.event.kind, q.event.venue) != same), None)
    alternative = alternative or (rest[0] if rest else None)
    return QuestPicks(pick, alternative)
