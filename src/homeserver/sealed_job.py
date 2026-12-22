"""Monthly sealed-evening job: on days 1-3 pick one evening, store it and pencil a hidden block.

Idempotent: `month` is unique, so a rerun in the same month (or a later day 1-3) changes nothing.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_taste_profile, get_whats_on, list_events
from homeserver.quest import Quest
from homeserver.quest_state import _done_titles, _history, event_ref
from homeserver.sealed import SealedPick, free_evenings, kind_bonus, pick
from homeserver.sources.whats_on.event import Event
from homeserver.store.db import OpenRepo
from homeserver.store.models import SealedEveningRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

LAST_PICK_DAY = 3


def month_key(now: datetime, tz: ZoneInfo) -> str:
    return now.astimezone(tz).strftime("%Y-%m")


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


def _rated(repo: Repository) -> list[tuple[str, int, bool]]:
    """(kind, rating, swapped) of every rated evening, the taste signal for the next pick."""
    rows = repo.session.scalars(
        select(SealedEveningRow).where(
            SealedEveningRow.status == "rated", SealedEveningRow.rating.is_not(None)
        )
    )
    return [
        (str(r.event.get("kind", "")), int(r.rating or 0), bool(r.event.get("swapped")))
        for r in rows
    ]


def choose(repo: Repository, settings: Settings, clock: Clock) -> SealedPick | None:
    tz = ZoneInfo(settings.timezone)
    whats_on = get_whats_on(repo, settings, clock)
    if whats_on is None or not whats_on.events:
        return None
    cal = list_events(repo, settings, clock)
    candidates = [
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
        if not e.seen
    ]
    today = clock.now().astimezone(tz).date()
    evenings = free_evenings(cal.events if cal else (), today, tz=tz)
    return pick(
        candidates,
        evenings,
        today,
        taste=get_taste_profile(repo, settings, clock, "film"),
        history=_history(repo),
        tz=tz,
        done_titles=_done_titles(repo),
        kind_bonus=kind_bonus(_rated(repo)),
    )


def run_sealed(repo: Repository, settings: Settings, clock: Clock) -> bool:
    """Store this month's pick; True when a new row was written. Caller commits."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    if now.astimezone(tz).day > LAST_PICK_DAY:
        return False
    month = month_key(now, tz)
    if repo.session.query(SealedEveningRow.id).filter_by(month=month).first() is not None:
        return False
    picked = choose(repo, settings, clock)
    if picked is None:
        return False
    result = repo.session.execute(
        insert(SealedEveningRow)
        .values(
            month=month,
            event=_snapshot(picked.pick),
            evening=picked.evening,
            reveal_at=picked.reveal_at,
            status="sealed",
            alternatives=[_snapshot(q) for q in picked.alternatives],
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["month"])
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


def make_sealed_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            if run_sealed(repo, settings, clock):
                repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("sealed evening pick failed")

    return job
