"""Person card: everything the hub already holds about one person, in one place.

A view over existing data (Circle stats, birthday and gift ideas, recent calendar events); nothing
new is collected. Each section is None when empty, so a person with only a birthday still gets a
card and a person with nothing known gets a minimal one. Muted Circle people have no card.
"""

import logging
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from homeserver.circle import Person, _matches, build_roster, get_circle
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.guest_mode import current_status
from homeserver.queries import upcoming_birthdays
from homeserver.store.repo import Repository

RECENT_EVENTS = 3

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BirthdaySection:
    month: int
    day: int
    next_date: date
    days_until: int
    turning: int | None
    notes: str | None


@dataclass(frozen=True)
class CircleSection:
    last_seen: date
    typical_gap_days: float
    ratio: float
    count: int
    target_gap_days: int | None


@dataclass(frozen=True)
class CardEvent:
    day: date
    summary: str


@dataclass(frozen=True)
class PersonCard:
    name: str
    aliases: tuple[str, ...]
    person_id: int | None  # circle_person id, when the person has settings
    birthday_id: int | None
    birthday: BirthdaySection | None = None
    gift_ideas: list[str] | None = None  # open ideas, oldest first
    circle: CircleSection | None = None
    recent_events: list[CardEvent] | None = None


@dataclass(frozen=True)
class Found:
    person: Person
    person_id: int | None
    birthday_id: int | None


def guests_present(repo: Repository, settings: Settings, clock: Clock) -> bool:
    """True while guest mode is on; when the check fails, behave as if guests are present."""
    try:
        return current_status(repo, settings, clock.now()).active
    except Exception:
        log.exception("person card guest check failed; treating as guest")
        return True


def find_person(
    repo: Repository,
    *,
    circle_id: int | None = None,
    birthday_id: int | None = None,
    name: str | None = None,
) -> Found | None:
    """The tracked person with this circle id, birthday id or (case-insensitive) name, first name
    or alias; None when unknown or muted."""
    wanted = name.strip().casefold() if name else None
    full_names = {p.id: p.name.casefold() for p in repo.list_people()}
    for person, pid, bid in build_roster(repo):
        if circle_id is not None and pid == circle_id:
            return Found(person, pid, bid)
        if birthday_id is not None and bid == birthday_id:
            return Found(person, pid, bid)
        if wanted is not None and (
            wanted == person.name.casefold()
            or wanted in (a.casefold() for a in person.aliases)
            or (bid is not None and wanted == full_names.get(bid))
        ):
            return Found(person, pid, bid)
    return None


def _recent_events(repo: Repository, person: Person, tz: ZoneInfo, today: date) -> list[CardEvent]:
    seen: set[tuple[date, str]] = set()
    for r in repo.list_records("gcal", "event_history"):
        title = str(r.payload.get("summary") or "")
        if r.payload.get("all_day"):
            day = date.fromisoformat(str(r.payload["start"])[:10])
        else:
            day = r.observed_at.astimezone(tz).date()
        if day <= today and _matches(title, person):
            seen.add((day, title))
    newest = sorted(seen, key=lambda e: (e[0], e[1]), reverse=True)[:RECENT_EVENTS]
    return [CardEvent(d, t) for d, t in newest]


def person_card(repo: Repository, settings: Settings, clock: Clock, found: Found) -> PersonCard:
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    person = found.person
    card = PersonCard(person.name, person.aliases, found.person_id, found.birthday_id)

    birthday = gifts = None
    if found.birthday_id is not None:
        for b in upcoming_birthdays(repo, settings, clock, 366):
            if b.person_id == found.birthday_id:
                birthday = BirthdaySection(b.month, b.day, b.date, b.days_until, b.turning, b.notes)
                gifts = b.gift_ideas or None
                break

    circle = None
    for e in get_circle(repo, settings, clock, None):
        if e.name == person.name:
            circle = CircleSection(
                e.last_seen, e.typical_gap_days, e.ratio, e.count, e.target_gap_days
            )
            break

    events = _recent_events(repo, person, tz, today) or None
    return PersonCard(
        card.name, card.aliases, card.person_id, card.birthday_id, birthday, gifts, circle, events
    )
