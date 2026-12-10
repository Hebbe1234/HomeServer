"""Event dossier: what the hub already knows about one calendar event.

`build_dossier` is a pure function over the event, past occurrences, people and the hourly
forecast. Every section is optional; an event with nothing to show gets an empty dossier.
Check-in data is deliberately not an input, so it can never leak into a dossier.
"""

import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Protocol
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.sky import sun_altitude
from homeserver.store.repo import Person

if TYPE_CHECKING:  # price_tags imports this module
    from homeserver.price_tags import PriceTag

SUNSET_ALTITUDE = -0.833  # degrees: the Sun's upper limb touches the horizon
SUNSET_STEP = timedelta(minutes=5)
FORECAST_HOUR = timedelta(hours=1)
_WORD = re.compile(r"[^\W\d_]+")


class EventLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def summary(self) -> str: ...
    @property
    def start(self) -> str: ...
    @property
    def end(self) -> str: ...
    @property
    def all_day(self) -> bool: ...


@dataclass(frozen=True)
class ForecastHour:
    start: datetime  # aware UTC; the hour it covers starts here
    temp_c: float
    precip_mm: float
    wind_kmh: float


@dataclass(frozen=True)
class PreviousSection:
    count: int
    last_date: date
    days_ago: int  # from today to the last previous occurrence
    typical_minutes: int | None  # median length of timed occurrences; None when all-day


@dataclass(frozen=True)
class BirthdaySection:
    person_id: int
    name: str
    birthday: date  # the person's first birthday on or after the event day
    days_after_event: int  # 0 when the event falls on the birthday
    turning: int | None


@dataclass(frozen=True)
class WeatherSection:
    temp_c: float
    precip_mm: float
    wind_kmh: float
    sunset: datetime | None  # aware, local zone; None when the Sun does not set that day


@dataclass(frozen=True)
class RelatedHit:
    title: str
    ref: str
    day: date | None
    source: str


@dataclass(frozen=True)
class Dossier:
    event_id: str
    title: str = ""  # the event's summary
    previous: PreviousSection | None = None
    birthday: BirthdaySection | None = None
    weather: WeatherSection | None = None
    related: tuple[RelatedHit, ...] = ()
    price: "PriceTag | None" = None  # what this kind of event usually costs; None under 3 samples

    @property
    def empty(self) -> bool:
        return (
            self.previous is None
            and self.birthday is None
            and self.weather is None
            and not self.related
            and self.price is None
        )


def normalise_title(title: str) -> str:
    """Lower case, no punctuation or digits, no one-letter words, single spaces.

    'Dinner w/ Jonas 2' and 'Dinner Jonas' both give 'dinner jonas'; 'Møde' gives 'møde'.
    """
    words = _WORD.findall(title.casefold())
    return " ".join(w for w in words if len(w) > 1)


def _instant(value: str, all_day: bool, tz: ZoneInfo) -> datetime:
    if all_day:
        return datetime.combine(date.fromisoformat(value[:10]), time(0), tzinfo=tz)
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _previous(
    event: EventLike,
    start: datetime,
    history: Sequence[EventLike],
    today: date,
    tz: ZoneInfo,
) -> PreviousSection | None:
    key = normalise_title(event.summary)
    if not key:
        return None
    found: dict[datetime, tuple[datetime, EventLike]] = {}
    for h in history:
        if h.id == event.id or normalise_title(h.summary) != key:
            continue
        try:
            when = _instant(h.start, h.all_day, tz)
        except ValueError:
            continue
        if when < start:
            found[when] = (when, h)  # snapshot and history can both hold an occurrence
    if not found:
        return None
    ordered = sorted(found.values(), key=lambda p: p[0])
    last = ordered[-1][0].astimezone(tz).date()
    lengths: list[float] = []
    for when, h in ordered:
        if h.all_day:
            continue
        try:
            minutes = (_instant(h.end, False, tz) - when).total_seconds() / 60
        except ValueError:
            continue
        if minutes > 0:
            lengths.append(minutes)
    typical = round(statistics.median(lengths)) if lengths else None
    return PreviousSection(len(ordered), last, (today - last).days, typical)


def _birthday_in_year(month: int, day: int, year: int) -> date:
    try:
        return date(year, month, day)
    except ValueError:  # 29 February in a common year
        return date(year, 2, 28)


def _birthday(
    event: EventLike, event_day: date, people: Sequence[Person]
) -> BirthdaySection | None:
    title = f" {normalise_title(event.summary)} "
    best: BirthdaySection | None = None
    for p in people:
        full = normalise_title(p.name)
        first = full.split(" ")[0] if full else ""
        if not first or not any(f" {name} " in title for name in {full, first}):
            continue
        when = _birthday_in_year(p.birth_month, p.birth_day, event_day.year)
        if when < event_day:
            when = _birthday_in_year(p.birth_month, p.birth_day, event_day.year + 1)
        section = BirthdaySection(
            p.id,
            p.name,
            when,
            (when - event_day).days,
            when.year - p.birth_year if p.birth_year is not None else None,
        )
        if best is None or section.days_after_event < best.days_after_event:
            best = section
    return best


def sunset_on(day: date, tz: ZoneInfo, lat: float, lon: float) -> datetime | None:
    """First moment after local noon where the Sun goes below the horizon, or None."""
    t = datetime.combine(day, time(12), tzinfo=tz).astimezone(UTC)
    end = t + timedelta(hours=14)
    up = sun_altitude(t, lat, lon) > SUNSET_ALTITUDE
    while up and t < end:
        t += SUNSET_STEP
        if sun_altitude(t, lat, lon) <= SUNSET_ALTITUDE:
            return t.astimezone(tz)
    return None


def _weather(
    start: datetime, forecast: Sequence[ForecastHour], tz: ZoneInfo, lat: float, lon: float
) -> WeatherSection | None:
    hour = start.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    row = next((h for h in forecast if h.start == hour), None)
    if row is None:
        return None
    return WeatherSection(
        row.temp_c,
        row.precip_mm,
        row.wind_kmh,
        sunset_on(start.astimezone(tz).date(), tz, lat, lon),
    )


def build_dossier(
    event: EventLike,
    history: Sequence[EventLike],
    people: Sequence[Person],
    forecast: Sequence[ForecastHour],
    clock: Clock,
    tz: ZoneInfo,
    lat: float,
    lon: float,
) -> Dossier:
    """The dossier sections that apply to `event`; weather only for timed, upcoming events."""
    now = clock.now()
    today = now.astimezone(tz).date()
    start = _instant(event.start, event.all_day, tz)
    weather = None
    if not event.all_day and start + FORECAST_HOUR > now:
        weather = _weather(start, forecast, tz, lat, lon)
    return Dossier(
        event.id,
        title=event.summary,
        previous=_previous(event, start, history, today, tz),
        birthday=_birthday(event, start.astimezone(tz).date(), people),
        weather=weather,
    )
