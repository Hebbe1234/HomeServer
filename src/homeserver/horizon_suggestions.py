"""What's-on suggestions for free evenings, shown when the horizon is empty."""

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.event_picker import Slot, free_slots, rank_events
from homeserver.queries import (
    TasteProfile,
    get_tasks,
    get_taste_profile,
    get_whats_on,
    list_events,
)
from homeserver.sources.whats_on.event import Event, dedupe_key
from homeserver.sources.whats_on.seen import normalize_title
from homeserver.store.repo import Repository


def _context(
    repo: Repository, settings: Settings, clock: Clock, tz: ZoneInfo
) -> tuple[list[Slot], list[Event], TasteProfile | None] | None:
    """Free slots, candidate events and taste for scoring; None without any What's-on events."""
    whats_on = get_whats_on(repo, settings, clock)
    if whats_on is None or not whats_on.events:
        return None
    cal = list_events(repo, settings, clock)
    tasks = get_tasks(repo, settings, clock)
    slots = free_slots(
        cal.events if cal is not None else (),
        tasks.tasks if tasks is not None else (),
        clock.now(),
        tz=tz,
    )
    events = [
        Event(
            kind=e.kind,
            title=e.title,
            venue=e.venue,
            start=e.start,
            url=e.url,
            end=e.end,
            provider=e.provider,
            language=e.language,
            three_d=e.three_d,
            price=e.price,
        )
        for e in whats_on.events
        if not e.seen  # a film already in the Letterboxd diary is not a new outing
    ]
    return slots, events, get_taste_profile(repo, settings, clock, "film")


@dataclass(frozen=True)
class HorizonSuggestion:
    id: str  # the What's-on event id (see `GET /whats-on/{id}/event.ics`)
    title: str
    kind: str
    venue: str
    starts_at: datetime
    ends_at: datetime | None
    url: str | None
    price: float | None
    reasons: list[str]


def horizon_suggestions(
    repo: Repository, settings: Settings, clock: Clock, limit: int = 3
) -> list[HorizonSuggestion]:
    """Up to `limit` distinct (by title) upcoming events that fit a free slot, best first.

    Read-only: nothing is stored.
    """
    tz = ZoneInfo(settings.timezone)
    context = _context(repo, settings, clock, tz)
    if context is None:
        return []
    slots, events, taste = context
    ranked = rank_events(slots, events, taste, {}, tz=tz)
    out: list[HorizonSuggestion] = []
    seen: set[str] = set()
    for q in ranked:
        e = q.event
        title = normalize_title(e.title)
        if title in seen or e.start <= clock.now():
            continue
        seen.add(title)
        out.append(
            HorizonSuggestion(
                id=dedupe_key(e),
                title=e.title,
                kind=e.kind,
                venue=e.venue,
                starts_at=e.start,
                ends_at=e.end,
                url=e.url,
                price=e.price,
                reasons=list(q.reasons),
            )
        )
        if len(out) == limit:
            break
    return out
