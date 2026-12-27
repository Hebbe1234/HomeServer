"""Moot detector storage and nightly job: store at most one open suggestion; never close a task.

The job only suggests. A task is completed by `POST /moot/{id}/close` (the existing complete-task
path); `keep` records that the task stays, and a kept task is never suggested again.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.moot import Event, MootContext, TaskInfo, suggest
from homeserver.queries import get_films, get_library, get_tasks, list_events
from homeserver.store.db import OpenRepo
from homeserver.store.models import MootSuggestionRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

DIARY_DAYS = 365 * 10
LIBRARY_MAX_AGE = timedelta(days=2)


class MootNotFound(Exception):
    pass


class MootConflict(Exception):
    pass


@dataclass(frozen=True)
class MootView:
    id: int
    task_id: str
    title: str
    signal: str
    why: str
    status: str
    created_at: datetime


def _view(row: MootSuggestionRow) -> MootView:
    return MootView(row.id, row.task_id, row.title, row.signal, row.why, row.status, row.created_at)


def get_open(repo: Repository) -> MootView | None:
    row = repo.session.scalars(
        select(MootSuggestionRow).where(MootSuggestionRow.status == "open")
    ).first()
    return _view(row) if row else None


def get_row(repo: Repository, moot_id: int) -> MootSuggestionRow:
    row = repo.session.get(MootSuggestionRow, moot_id)
    if row is None:
        raise MootNotFound(f"no moot suggestion {moot_id}")
    return row


def mark_answered(repo: Repository, row: MootSuggestionRow, status: str, now: datetime) -> None:
    """Record the answer on an open row (MootConflict when already answered). Caller commits."""
    if row.status != "open":
        raise MootConflict(f"suggestion {row.id} is already {row.status}")
    row.status = status
    row.answered_at = now


def _events(repo: Repository, settings: Settings, clock: Clock) -> list[Event]:
    result = list_events(repo, settings, clock)
    events: list[Event] = []
    for e in result.events if result else ():
        end = date.fromisoformat(e.end[:10])
        if e.all_day:
            end -= timedelta(days=1)  # Google's all-day end is exclusive
        events.append(Event(e.summary, max(end, date.fromisoformat(e.start[:10]))))
    return events


def _context(repo: Repository, settings: Settings, clock: Clock) -> MootContext:
    tz = ZoneInfo(settings.timezone)
    library = get_library(repo, settings, clock)
    fresh = library is not None and clock.now() - library.as_of <= LIBRARY_MAX_AGE
    films = get_films(repo, settings, clock, days=DIARY_DAYS)
    return MootContext(
        today=clock.now().astimezone(tz).date(),
        events=_events(repo, settings, clock),
        loans=[loan.title for loan in library.loans] if library is not None and fresh else None,
        diary=[f.title for f in films.films] if films else [],
    )


def run_moot(repo: Repository, settings: Settings, clock: Clock) -> bool:
    """Store a new open suggestion; True when a row was written. Caller commits."""
    result = get_tasks(repo, settings, clock)
    if result is None:
        return False
    live = {t.id for t in result.tasks}
    now = clock.now()
    current = repo.session.scalars(
        select(MootSuggestionRow).where(MootSuggestionRow.status == "open")
    ).first()
    if current is not None:
        if current.task_id in live:
            return False  # still waiting for an answer
        current.status = "closed"  # the task is gone from Todoist: nothing left to ask
        current.answered_at = now
        repo.session.flush()
    kept = set(
        repo.session.scalars(
            select(MootSuggestionRow.task_id).where(MootSuggestionRow.status == "kept")
        )
    )
    tasks = [TaskInfo(t.id, t.content) for t in result.tasks]
    found = suggest(tasks, _context(repo, settings, clock), kept)
    if found is None:
        return False
    title = next(t.title for t in tasks if t.id == found.task_id)
    repo.session.add(
        MootSuggestionRow(
            task_id=found.task_id,
            title=title,
            signal=found.signal,
            why=found.why,
            status="open",
            created_at=now,
        )
    )
    repo.session.flush()
    return True


def make_moot_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            run_moot(repo, settings, clock)
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("moot detector failed")

    return job
