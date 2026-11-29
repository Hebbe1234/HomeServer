"""Before-you-go and re-entry cards around away windows (trips, long absences).

Pure functions fed by existing queries: the state machine (`reentry_state`), what falls due
while away (`before_you_go`) and what piled up (`reentry`, ranked and capped).
"""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.away import DEFAULT_TZ, AwayWindow
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import away_windows, get_current_weather, get_library, get_tasks
from homeserver.store.repo import Repository

State = Literal["before", "away", "back", "none"]
Kind = Literal["loan", "reservation", "birthday", "task"]
Reason = Literal["overdue", "due_today", "due_soon", "ready", "missed", "soon"]

MAX_LINES = 5
DAY_ONE_LINES = 3
SOON_DAYS = 3  # a loan due or a birthday within this many days still earns a line


@dataclass(frozen=True)
class Entry:
    kind: Kind
    title: str
    day: date | None  # due day, pickup-by day or birthday; None when undated
    reason: Reason | None = None


@dataclass(frozen=True)
class WeatherNow:
    temperature_c: float
    weather_code: int


@dataclass(frozen=True)
class BeforeYouGo:
    window: AwayWindow
    loans: list[Entry]
    birthdays: list[Entry]
    tasks: list[Entry]
    weather: WeatherNow | None


@dataclass(frozen=True)
class Reentry:
    lines: list[Entry]  # at most MAX_LINES (fewer on day one)
    hidden_overdue: int  # overdue items that are not among the lines
    show_all: list[Entry]  # everything that piled up, ranked, including overdue tasks


def _is_ongoing(window: AwayWindow, now: datetime) -> bool:
    # A presence block still running is cut at `now`, so it ends exactly there.
    return window.start <= now < window.end or (
        window.end == now and "presence" in window.source.split("+")
    )


def reentry_state(
    now: datetime, windows: Sequence[AwayWindow], lead_days: int, back_days: int
) -> tuple[State, AwayWindow | None]:
    """Away beats before (a trip starts within `lead_days`), which beats back (one ended less
    than `back_days` ago). The window that decides is returned with the state."""
    for w in windows:
        if _is_ongoing(w, now):
            return "away", w
    upcoming = [w for w in windows if now < w.start <= now + timedelta(days=lead_days)]
    if upcoming:
        return "before", min(upcoming, key=lambda w: w.start)
    ended = [w for w in windows if w.end <= now < w.end + timedelta(days=back_days)]
    if ended:
        return "back", max(ended, key=lambda w: w.end)
    return "none", None


def before_you_go(
    window: AwayWindow,
    today: date,
    loans: Sequence[Entry],
    birthdays: Sequence[Entry],
    tasks: Sequence[Entry],
    weather: WeatherNow | None,
    tz: ZoneInfo = DEFAULT_TZ,
) -> BeforeYouGo:
    """Loans, birthdays and tasks dated from today up to the last day of the window."""
    last = window.end.astimezone(tz).date()

    def inside(entries: Sequence[Entry]) -> list[Entry]:
        found = [e for e in entries if e.day is not None and today <= e.day <= last]
        return sorted(found, key=lambda e: (e.day or today, e.title))

    return BeforeYouGo(window, inside(loans), inside(birthdays), inside(tasks), weather)


def _classify(entry: Entry, today: date) -> Entry | None:
    """The entry with its reason, or None when it does not belong on the re-entry card."""
    if entry.day is None:
        return None
    ahead = (entry.day - today).days
    if entry.kind == "task":
        if ahead < 0:
            return replace(entry, reason="overdue")
        return replace(entry, reason="due_today") if ahead == 0 else None
    if entry.kind == "loan":
        if ahead < 0:
            return replace(entry, reason="overdue")
        return replace(entry, reason="due_soon") if ahead <= SOON_DAYS else None
    if entry.kind == "reservation":
        return replace(entry, reason="ready")
    if ahead < 0:
        return replace(entry, reason="missed")
    return replace(entry, reason="soon") if ahead <= SOON_DAYS else None


_RANK: dict[str | None, int] = {
    "overdue": 0,
    "due_today": 1,
    "ready": 2,
    "due_soon": 3,
    "missed": 4,
    "soon": 5,
}


def reentry(today: date, entries: Sequence[Entry], day_one: bool) -> Reentry:
    """What piled up while away. Overdue tasks never get a line: they only appear in
    `show_all` and in the `hidden_overdue` count."""
    ranked = sorted(
        (c for e in entries if (c := _classify(e, today)) is not None),
        key=lambda e: (_RANK[e.reason], e.day or today, e.title),
    )
    cap = DAY_ONE_LINES if day_one else MAX_LINES
    candidates = [e for e in ranked if not (e.kind == "task" and e.reason == "overdue")]
    lines = candidates[:cap]
    hidden_overdue = sum(1 for e in ranked if e.reason == "overdue" and e not in lines)
    return Reentry(lines, hidden_overdue, ranked)


def birthday_on(month: int, day: int, year: int) -> date:
    """The day a birthday is observed in `year` (28 Feb for 29 Feb in a non-leap year)."""
    if month == 2 and day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, month, day)


@dataclass(frozen=True)
class ReentryResult:
    state: State
    window: AwayWindow | None
    day_one: bool  # first day after coming back: a deliberately light card
    before: BeforeYouGo | None
    back: Reentry | None


def _birthdays(repo: Repository, first: date, last: date) -> list[Entry]:
    found = []
    for p in repo.list_people():
        for year in range(first.year, last.year + 1):
            when = birthday_on(p.birth_month, p.birth_day, year)
            if first <= when <= last:
                found.append(Entry("birthday", p.name, when))
    return found


def _due_day(due: str | None) -> date | None:
    return date.fromisoformat(due[:10]) if due else None


def get_reentry(repo: Repository, settings: Settings, clock: Clock) -> ReentryResult:
    """The before-you-go card, the re-entry card or neither, depending on the away state."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    state, window = reentry_state(
        now,
        away_windows(repo, settings, clock),
        settings.reentry_lead_days,
        settings.reentry_back_days,
    )
    if window is None or state in ("away", "none"):
        return ReentryResult(state, window, False, None, None)

    library = get_library(repo, settings, clock)
    tasks = get_tasks(repo, settings, clock)
    loans = [Entry("loan", x.title, x.due) for x in library.loans] if library else []
    task_entries = [Entry("task", t.content, _due_day(t.due)) for t in tasks.tasks] if tasks else []
    if state == "before":
        last = window.end.astimezone(tz).date()
        weather = get_current_weather(repo, settings, clock)
        return ReentryResult(
            state,
            window,
            False,
            before_you_go(
                window,
                today,
                loans,
                _birthdays(repo, today, last),
                task_entries,
                WeatherNow(weather.temperature_c, weather.weather_code) if weather else None,
                tz,
            ),
            None,
        )
    left = window.start.astimezone(tz).date()
    day_one = window.end.astimezone(tz).date() == today
    reservations = (
        [
            Entry("reservation", r.title, r.pickup_by or today)
            for r in library.reservations
            if r.state == "ready"
        ]
        if library
        else []
    )
    entries = (
        loans
        + reservations
        + task_entries
        + _birthdays(repo, left, today + timedelta(days=SOON_DAYS))
    )
    return ReentryResult(state, window, day_one, None, reentry(today, entries, day_one))
