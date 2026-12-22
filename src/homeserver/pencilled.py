"""Pencilled blocks from the hub's own data: Todoist tasks placed in the free gaps of the week.

Glue around the pure `pencil_blocks`: reads the latest task and calendar snapshots, applies the
hidden label and the label-duration defaults, and returns blocks with the task title attached.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pencil import (
    Interval,
    PencilSettings,
    PencilTask,
    pencil_blocks,
    sealed_block,
)
from homeserver.queries import list_events
from homeserver.sources.todoist.duration import effective_duration
from homeserver.store.models import SealedEveningRow
from homeserver.store.repo import Repository

PENCIL_DAYS = 14


@dataclass(frozen=True)
class PencilledBlock:
    task_id: str
    title: str
    start: datetime
    end: datetime


def busy_intervals(repo: Repository, settings: Settings, clock: Clock) -> list[Interval]:
    """Timed calendar events from the latest snapshot as (start, end) pairs."""
    events = list_events(repo, settings, clock)
    return [
        (datetime.fromisoformat(e.start), datetime.fromisoformat(e.end))
        for e in (events.events if events else [])
        if not e.all_day
    ]


def get_pencilled(
    repo: Repository, settings: Settings, clock: Clock, days: int = PENCIL_DAYS
) -> list[PencilledBlock]:
    """Blocks for the next `days` days, sorted by start: Todoist tasks in free gaps plus any
    sealed evening (under its fixed label)."""
    blocks = _task_blocks(repo, settings, clock, days) + _sealed_blocks(repo, clock, days)
    return sorted(blocks, key=lambda b: (b.start, b.task_id))


def _sealed_blocks(repo: Repository, clock: Clock, days: int) -> list[PencilledBlock]:
    now = clock.now()
    rows = repo.session.scalars(
        select(SealedEveningRow).where(
            SealedEveningRow.status.in_(("sealed", "swapped", "revealed")),
            SealedEveningRow.reveal_at + timedelta(hours=2) > now,
        )
    )
    out: list[PencilledBlock] = []
    for row in rows:
        start = datetime.fromisoformat(row.event["starts_at"])
        end = datetime.fromisoformat(row.event["ends_at"] or start.isoformat())
        if start > now + timedelta(days=days):
            continue
        block = sealed_block(str(row.id), start, max(end, start + timedelta(hours=2)))
        out.append(PencilledBlock(block.task_id, block.label or "", block.start, block.end))
    return out


def _task_blocks(
    repo: Repository, settings: Settings, clock: Clock, days: int
) -> list[PencilledBlock]:
    tz = ZoneInfo(settings.timezone)
    record = repo.latest_record("todoist", "task_snapshot")
    if record is None:
        return []
    raw = {str(t["id"]): t for t in record.payload["tasks"]}
    hidden = settings.todoist_hidden_label
    tasks = [
        PencilTask(
            id=tid,
            minutes=effective_duration(t, settings),
            due=_due_day(t.get("due")),
            priority=int(t.get("priority", 1)),
            hidden=bool(hidden) and hidden in t.get("labels", []),
        )
        for tid, t in raw.items()
    ]
    busy = busy_intervals(repo, settings, clock)
    blocks = pencil_blocks(tasks, busy, days, PencilSettings(tz=tz), clock.now())
    return [
        PencilledBlock(b.task_id, str(raw[b.task_id]["content"]), b.start, b.end) for b in blocks
    ]


def _due_day(value: object) -> date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
