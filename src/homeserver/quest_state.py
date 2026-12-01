"""Quest state: one proposal per Sunday/Thursday period and its lifecycle.

`get_quest` is the only reader and creates the proposal lazily (first request in a period), so
no scheduler job is needed. Lifecycle: proposed -> accepted -> went; `swap` replaces a proposal
with its alternative once per period; a quest whose event passed unmarked becomes expired, and an
accepted quest is stamped `went` when a matching calendar event has started.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import (
    TasteProfile,
    get_tasks,
    get_taste_profile,
    get_whats_on,
    list_events,
)
from homeserver.quest import (
    PastQuest,
    Quest,
    Slot,
    free_slots,
    pick_quests,
    rank_quests,
)
from homeserver.sources.whats_on.event import Event, dedupe_key
from homeserver.sources.whats_on.seen import normalize_title
from homeserver.store.models import QuestRow
from homeserver.store.repo import Repository

PERIOD_DAYS = (3, 6)  # Thursday and Sunday start a period
OPEN = ("proposed", "accepted")
DEFAULT_LENGTH = timedelta(hours=3)  # how long an event without an end time counts as running
HISTORY = 10


class QuestNotFound(Exception):
    pass


class QuestConflict(Exception):
    pass


@dataclass(frozen=True)
class QuestItem:
    title: str
    kind: str
    venue: str
    starts_at: datetime
    ends_at: datetime | None
    url: str | None
    price: float | None
    reasons: list[str]
    id: int | None = None
    status: str | None = None
    can_swap: bool = False


@dataclass(frozen=True)
class QuestResult:
    quest: QuestItem | None
    alternative: QuestItem | None = None
    reason: str | None = None
    notes: list[str] = field(default_factory=list)


def period_key(now: datetime, tz: ZoneInfo) -> str:
    """The date of the most recent Sunday or Thursday (home zone), today included."""
    day = now.astimezone(tz).date()
    while day.weekday() not in PERIOD_DAYS:
        day -= timedelta(days=1)
    return day.isoformat()


def event_ref(event: Event) -> str:
    start = event.start.astimezone(UTC).strftime("%Y%m%dT%H%M")
    return f"{event.kind}|{normalize_title(event.venue)}|{start}|{normalize_title(event.title)}"[
        :255
    ]


def _snapshot(q: Quest) -> dict[str, Any]:
    e = q.event
    return {
        "title": e.title,
        "kind": e.kind,
        "venue": e.venue,
        "starts_at": e.start.isoformat(),
        "ends_at": e.end.isoformat() if e.end else None,
        "url": e.url,
        "price": e.price,
        "reasons": list(q.reasons),
        "event_ref": event_ref(e),
    }


def _item(snap: dict[str, Any], row: QuestRow | None = None, can_swap: bool = False) -> QuestItem:
    return QuestItem(
        title=snap["title"],
        kind=snap["kind"],
        venue=snap["venue"],
        starts_at=datetime.fromisoformat(snap["starts_at"]),
        ends_at=datetime.fromisoformat(snap["ends_at"]) if snap.get("ends_at") else None,
        url=snap.get("url"),
        price=snap.get("price"),
        reasons=list(snap.get("reasons", [])),
        id=row.id if row else None,
        status=row.status if row else None,
        can_swap=can_swap,
    )


def _ends_at(row: QuestRow) -> datetime:
    end = row.detail.get("ends_at")
    return datetime.fromisoformat(end) if end else row.starts_at + DEFAULT_LENGTH


def _swapped_in(repo: Repository, week: str) -> bool:
    stmt = select(QuestRow.id).where(QuestRow.week == week, QuestRow.status == "swapped").limit(1)
    return repo.session.scalars(stmt).first() is not None


def _result(repo: Repository, row: QuestRow) -> QuestResult:
    alt = row.detail.get("alternative")
    open_row = row.status in OPEN
    can_swap = open_row and alt is not None and not _swapped_in(repo, row.week)
    return QuestResult(
        quest=_item(row.detail, row, can_swap),
        alternative=_item(alt) if alt and open_row else None,
    )


def _calendar_match(row: QuestRow, events: list[Any], tz: ZoneInfo) -> bool:
    wanted = normalize_title(row.title)
    if not wanted:
        return False
    day = row.starts_at.astimezone(tz).date()
    for ev in events:
        if ev.all_day:
            continue
        start = datetime.fromisoformat(ev.start)
        start = start.replace(tzinfo=tz) if start.tzinfo is None else start
        if start.astimezone(tz).date() != day:
            continue
        name = normalize_title(ev.summary)
        if name and (wanted in name or name in wanted):
            return True
    return False


def _housekeeping(
    repo: Repository, settings: Settings, clock: Clock, tz: ZoneInfo, week: str
) -> None:
    """Stamp accepted quests as went, then expire what passed or was never answered."""
    now = clock.now()
    rows = list(repo.session.scalars(select(QuestRow).where(QuestRow.status.in_(OPEN))))
    if not rows:
        return
    snapshot = list_events(repo, settings, clock)
    events = snapshot.events if snapshot else []
    for row in rows:
        if row.status == "accepted" and row.starts_at <= now and _calendar_match(row, events, tz):
            row.status = "went"
        elif now > _ends_at(row) or (row.status == "proposed" and row.week != week):
            row.status = "expired"
    repo.session.flush()


def _history(repo: Repository) -> list[PastQuest]:
    stmt = (
        select(QuestRow)
        .where(QuestRow.status.in_(("accepted", "went")))
        .order_by(QuestRow.starts_at.desc())
        .limit(HISTORY)
    )
    rows = list(repo.session.scalars(stmt))[::-1]
    return [PastQuest(r.detail.get("kind", ""), r.detail.get("venue", "")) for r in rows]


def _done_titles(repo: Repository) -> list[str]:
    """Titles of quests already gone to (or accepted): never propose the same thing twice."""
    stmt = select(QuestRow.title).where(QuestRow.status.in_(("accepted", "went")))
    return list(repo.session.scalars(stmt))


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
        if not e.seen  # a film already in the Letterboxd diary is not a new adventure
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

    Read-only: nothing is stored, unlike the weekly quest proposal.
    """
    tz = ZoneInfo(settings.timezone)
    context = _context(repo, settings, clock, tz)
    if context is None:
        return []
    slots, events, taste = context
    ranked = rank_quests(
        slots, events, taste, {}, _history(repo), tz=tz, done_titles=_done_titles(repo)
    )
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


def _propose(
    repo: Repository, settings: Settings, clock: Clock, tz: ZoneInfo, week: str
) -> QuestRow | None:
    now = clock.now()
    context = _context(repo, settings, clock, tz)
    if context is None:
        return None
    slots, events, taste = context
    picks = pick_quests(
        slots, events, taste, {}, _history(repo), tz=tz, done_titles=_done_titles(repo)
    )
    if picks is None:
        return None
    snap = _snapshot(picks.pick)
    snap["alternative"] = _snapshot(picks.alternative) if picks.alternative else None
    stmt = (
        insert(QuestRow)
        .values(
            week=week,
            event_ref=snap["event_ref"],
            title=snap["title"],
            starts_at=picks.pick.event.start,
            status="proposed",
            created_at=now,
            detail=snap,
        )
        .on_conflict_do_nothing()
        .returning(QuestRow.id)
    )
    new_id = repo.session.execute(stmt).scalar()
    return repo.session.get(QuestRow, new_id) if new_id is not None else None


def get_quest(repo: Repository, settings: Settings, clock: Clock) -> QuestResult:
    """The current pick and alternative; proposes on the first request of a period."""
    tz = ZoneInfo(settings.timezone)
    week = period_key(clock.now(), tz)
    _housekeeping(repo, settings, clock, tz, week)
    rows = list(
        repo.session.scalars(
            select(QuestRow)
            .where((QuestRow.status.in_(OPEN)) | (QuestRow.week == week))
            .order_by(QuestRow.created_at.desc(), QuestRow.id.desc())
        )
    )
    open_row = next((r for r in rows if r.status in OPEN), None)
    if open_row is not None:
        return _result(repo, open_row)
    this_period = next(
        (r for r in rows if r.week == week and r.status in ("went", "expired")), None
    )
    if this_period is not None:
        return _result(repo, this_period)
    created = _propose(repo, settings, clock, tz, week)
    if created is None:
        return QuestResult(None, reason="nothing fits your free evenings and weekends this week")
    return _result(repo, created)


def _row(repo: Repository, quest_id: int) -> QuestRow:
    row = repo.session.get(QuestRow, quest_id)
    if row is None:
        raise QuestNotFound(f"no quest {quest_id}")
    return row


def accept_quest(repo: Repository, quest_id: int) -> QuestResult:
    row = _row(repo, quest_id)
    if row.status == "proposed":
        row.status = "accepted"
    elif row.status not in ("accepted", "went"):
        raise QuestConflict(f"a {row.status} quest cannot be accepted")
    repo.session.flush()
    return _result(repo, row)


def went_quest(repo: Repository, quest_id: int) -> QuestResult:
    row = _row(repo, quest_id)
    if row.status in OPEN:
        row.status = "went"
    elif row.status != "went":
        raise QuestConflict(f"a {row.status} quest cannot be marked as went")
    repo.session.flush()
    return _result(repo, row)


def swap_quest(repo: Repository, clock: Clock, quest_id: int) -> QuestResult:
    """Replace an open quest with its alternative, once per period (a repeat is a 409).

    Swapping a quest that was already swapped returns the quest that replaced it.
    """
    row = _row(repo, quest_id)
    if row.status == "swapped":
        current = repo.session.scalars(
            select(QuestRow)
            .where(QuestRow.week == row.week, QuestRow.id > row.id)
            .order_by(QuestRow.id.desc())
        ).first()
        if current is None:
            raise QuestConflict("the swapped quest has no replacement")
        return _result(repo, current)
    if row.status not in OPEN:
        raise QuestConflict(f"a {row.status} quest cannot be swapped")
    alt = row.detail.get("alternative")
    if _swapped_in(repo, row.week):
        raise QuestConflict("already swapped this period")
    if not alt:
        raise QuestConflict("there is no alternative to swap to")
    row.status = "swapped"
    repo.session.flush()  # free the open slot before the replacement takes it
    new = QuestRow(
        week=row.week,
        event_ref=alt["event_ref"],
        title=alt["title"],
        starts_at=datetime.fromisoformat(alt["starts_at"]),
        status="proposed",
        created_at=clock.now(),
        detail={**alt, "alternative": None},
    )
    repo.session.add(new)
    repo.session.flush()
    return _result(repo, new)


def quest_brief_line(repo: Repository, settings: Settings, clock: Clock) -> str | None:
    """ "Side quest: Wed 19:30 Kunsten late opening" on a quest day while a proposal is open.

    Read only: it never creates a proposal (the Day screen or `get_quest` does) and ignores
    quests that already started.
    """
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    if now.astimezone(tz).weekday() not in PERIOD_DAYS:
        return None
    stmt = (
        select(QuestRow)
        .where(QuestRow.status.in_(OPEN), QuestRow.starts_at > now)
        .order_by(QuestRow.created_at.desc(), QuestRow.id.desc())
        .limit(1)
    )
    row = repo.session.scalars(stmt).first()
    if row is None:
        return None
    return f"Side quest: {row.starts_at.astimezone(tz):%a %H:%M} {row.title}"


@dataclass(frozen=True)
class QuestStamps:
    stamps: list[QuestItem]  # went quests, newest first
    month_count: int  # stamps whose event date falls in the current month (home zone)


def list_stamps(
    repo: Repository, settings: Settings, clock: Clock, limit: int = 100
) -> QuestStamps:
    tz = ZoneInfo(settings.timezone)
    rows = list(
        repo.session.scalars(
            select(QuestRow)
            .where(QuestRow.status == "went")
            .order_by(QuestRow.starts_at.desc(), QuestRow.id.desc())
        )
    )
    today = clock.now().astimezone(tz).date()
    month = sum(
        1
        for r in rows
        if (d := r.starts_at.astimezone(tz).date()).year == today.year and d.month == today.month
    )
    return QuestStamps([_item(r.detail, r) for r in rows[:limit]], month)
