"""Library events matched to the owner's life: pickups, loans, reading and free evenings.

`match_library_events` is a pure function over the stored library events (What's on kind
`library`), the reservations and loans, reading terms (authors and tags) and the free evenings.
The best match becomes a Horizon pick and one brief line. Nothing matches, nothing is shown.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.horizon import HorizonPick
from homeserver.library_branches import find_branch
from homeserver.queries import LoanResult, ReservationResult, WhatsOnEvent
from homeserver.store.repo import Repository

LOAN_DUE_DAYS = 7
EVENING_HOUR = 17
MIN_TERM_LENGTH = 4
LOOKAHEAD_DAYS = 7

# Branch plus free evening (5) beats a topic alone (3); the order of the rules is the ranking.
_SCORES = {"reservation": 4, "topic": 3, "loan": 2, "free_evening": 1}
_REASON_TEXT = {
    "reservation": "your reservation is ready there",
    "loan": "a loan is due this week",
    "topic": "it matches your reading",
    "free_evening": "your evening is free",
}
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class LibraryMatch:
    event: WhatsOnEvent
    reasons: list[str]  # "reservation", "topic", "loan", "free_evening", best first
    score: int

    def pick(self) -> HorizonPick:
        return HorizonPick(f"{self.event.title} at {self.event.venue}", self.event.start.date())


def _same_branch(venue: str, pickup: str | None) -> bool:
    a, b = find_branch(venue), find_branch(pickup)
    if a is not None and b is not None:
        return a is b
    return bool(pickup) and (
        venue.casefold() in str(pickup).casefold() or str(pickup).casefold() in venue.casefold()
    )


def match_library_events(
    events: Iterable[WhatsOnEvent],
    reservations: Iterable[ReservationResult],
    loans: Iterable[LoanResult],
    reading_terms: Iterable[str],
    free_evenings: Collection[date],
    now: datetime,
) -> LibraryMatch | None:
    """The best matching upcoming library event, or None. Rules: same branch as a ready
    reservation; a loan due within 7 days (event on or before the due date, any branch); a
    reading author or tag in the title; an evening event on a free evening."""
    today = now.date()
    ready = [r for r in reservations if r.state == "ready"]
    due = [ln.due for ln in loans if today <= ln.due <= today + timedelta(days=LOAN_DUE_DAYS)]
    terms = sorted(
        {t.casefold().strip() for t in reading_terms if len(t.strip()) >= MIN_TERM_LENGTH}
    )
    best: tuple[tuple[int, datetime, str, str], LibraryMatch] | None = None
    for e in events:
        if e.kind != "library" or e.start <= now:
            continue
        reasons: list[str] = []
        if any(_same_branch(e.venue, r.pickup_branch) for r in ready):
            reasons.append("reservation")
        if any(t in e.title.casefold() for t in terms):
            reasons.append("topic")
        if any(e.start.date() <= d for d in due):
            reasons.append("loan")
        if e.start.hour >= EVENING_HOUR and e.start.date() in free_evenings:
            reasons.append("free_evening")
        if not reasons:
            continue
        score = sum(_SCORES[r] for r in reasons)
        key = (-score, e.start, e.venue, e.title)
        if best is None or key < best[0]:
            best = (key, LibraryMatch(e, reasons, score))
    return best[1] if best else None


def library_event_line(match: LibraryMatch | None, today: date) -> str | None:
    """'Thursday 17:00 free event X at Y, your reservation is ready there.'"""
    if match is None:
        return None
    e = match.event
    day = e.start.date()
    word = (
        "Today"
        if day == today
        else "Tomorrow"
        if day == today + timedelta(days=1)
        else _WEEKDAYS[day.weekday()]
    )
    why = " and ".join(_REASON_TEXT[r] for r in match.reasons[:2])
    free = "free " if e.free else ""
    return f"{word} {e.start:%H:%M} {free}event {e.title} at {e.venue}, {why}."


def _reading_terms(repo: Repository) -> list[str]:
    terms: list[str] = []
    for r in repo.list_records("storygraph", "book"):
        if r.payload.get("read_status") in ("to-read", "currently-reading"):
            terms += [str(a) for a in r.payload.get("authors") or []]
            terms += [str(t) for t in r.payload.get("tags") or []]
    for r in repo.list_records("instapaper", "bookmark"):
        p = r.payload
        if not p.get("gone") and not p.get("archived") and p.get("folder") != "archive":
            terms += [str(t) for t in p.get("tags") or []]
    return terms


def _free_evenings(repo: Repository, settings: Settings, clock: Clock) -> set[date]:
    from homeserver.queries import list_events

    tz = ZoneInfo(settings.timezone)
    snapshot = list_events(repo, settings, clock)
    if snapshot is None or snapshot.stale:
        return set()
    today = clock.now().astimezone(tz).date()
    busy: list[tuple[datetime, datetime]] = []
    for c in snapshot.events:
        if c.all_day:
            continue
        a, b = datetime.fromisoformat(c.start), datetime.fromisoformat(c.end)
        busy.append(
            (a if a.tzinfo else a.replace(tzinfo=tz), b if b.tzinfo else b.replace(tzinfo=tz))
        )
    free: set[date] = set()
    for n in range(LOOKAHEAD_DAYS + 1):
        day = today + timedelta(days=n)
        start = datetime(day.year, day.month, day.day, EVENING_HOUR, tzinfo=tz)
        end = start + timedelta(hours=4)
        if not any(a < end and b > start for a, b in busy):
            free.add(day)
    return free


def get_library_match(repo: Repository, settings: Settings, clock: Clock) -> LibraryMatch | None:
    from homeserver.queries import get_library, get_whats_on

    whats_on = get_whats_on(repo, settings, clock, kind="library")
    if whats_on is None or whats_on.stale:
        return None
    library = get_library(repo, settings, clock)
    return match_library_events(
        whats_on.events,
        library.reservations if library else [],
        library.loans if library else [],
        _reading_terms(repo),
        _free_evenings(repo, settings, clock),
        clock.now(),
    )


def get_library_event_line(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    return library_event_line(get_library_match(repo, settings, clock), today)


def get_library_horizon_picks(
    repo: Repository, settings: Settings, clock: Clock
) -> list[HorizonPick]:
    m = get_library_match(repo, settings, clock)
    return [m.pick()] if m else []
