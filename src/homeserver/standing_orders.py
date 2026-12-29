"""Standing orders: one registry of everything the hub has promised to do for the owner.

Each feature that quietly holds a future obligation registers a provider: a function that takes a
repository and the current time and returns its open promises (docs/standing-orders.md). The
registry only lists; it never repairs. A provider that raises is isolated: it shows up as one
error entry and the other providers still answer.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from homeserver.core.config import Settings
from homeserver.rhythms import get_overdue_rhythms
from homeserver.store.models import HubTaskRow, TapEventRow, TapTagRow
from homeserver.store.repo import Repository
from homeserver.tap import DUE_WINDOW
from homeserver.tripwires import REARM_AFTER

logger = logging.getLogger(__name__)

ERROR_KIND_PREFIX = "error"


@dataclass(frozen=True)
class Promise:
    """One open promise. `key` is unique within the registry, `kind` names the provider."""

    key: str
    kind: str
    text: str  # owner-facing words
    next_fire_at: datetime | None  # earliest time it can fire; None when it depends on data
    depends_on_source: str | None  # source whose freshness the promise needs, if any
    link: str | None  # where the owning feature lives
    error: bool = False  # True for the entry that stands in for a provider that raised


Provider = Callable[[Repository, datetime, Settings], list[Promise]]

_PROVIDERS: dict[str, Provider] = {}


def register_provider(kind: str, fn: Provider) -> None:
    """Register `fn` as the provider of `kind`; registering a kind twice is a programming error."""
    if kind in _PROVIDERS:
        raise ValueError(f"standing-orders provider {kind!r} is already registered")
    _PROVIDERS[kind] = fn


def registered_kinds() -> list[str]:
    return sorted(_PROVIDERS)


def list_promises(
    repo: Repository,
    now: datetime,
    settings: Settings,
    instead: Mapping[str, Provider] | None = None,
) -> list[Promise]:
    """Every open promise of every provider, soonest first, those without a time last.

    `instead` replaces the registered provider of a kind for this call.
    """
    found: list[Promise] = []
    for kind, fn in {**_PROVIDERS, **(instead or {})}.items():
        try:
            found.extend(fn(repo, now, settings))
        except Exception as exc:
            logger.exception("standing-orders provider %s failed", kind)
            found.append(
                Promise(
                    key=f"{ERROR_KIND_PREFIX}:{kind}",
                    kind=kind,
                    text=f"Could not list the {kind} promises ({type(exc).__name__})",
                    next_fire_at=None,
                    depends_on_source=None,
                    link=None,
                    error=True,
                )
            )
    found.sort(
        key=lambda p: (p.next_fire_at is None, p.next_fire_at or now, p.kind, p.key),
    )
    return found


def _midnight(day: date, settings: Settings) -> datetime:
    return datetime.combine(day, time.min, tzinfo=ZoneInfo(settings.timezone))


def tripwire_promises(repo: Repository, now: datetime, settings: Settings) -> list[Promise]:
    """Open tripwires; one that fired and re-arms is next armed after the rest period."""
    return [
        Promise(
            key=f"tripwire:{t.id}",
            kind="tripwire",
            text=f"Tell me when: {t.text}",
            next_fire_at=t.fired_at + REARM_AFTER if t.fired_at is not None else None,
            depends_on_source=t.source,
            link="/tripwires",
        )
        for t in repo.list_tripwires("open")
    ]


def cooling_off_promises(repo: Repository, now: datetime, settings: Settings) -> list[Promise]:
    """Drawer items without an outcome: the hub asks again on the decision day."""
    return [
        Promise(
            key=f"cooling-off:{i.id}",
            kind="cooling_off",
            text=f"Decide on {i.name} ({i.price_dkk} kr)",
            next_fire_at=_midnight(i.decide_on, settings),
            depends_on_source=None,
            link="/cooling-off",
        )
        for i in repo.list_cooling_items()
        if i.outcome is None
    ]


def rhythm_promises(repo: Repository, now: datetime, settings: Settings) -> list[Promise]:
    """Overdue rhythms that are not muted: the hub nudges until they are done or muted."""

    class _At:
        def now(self) -> datetime:
            return now

    return [
        Promise(
            key=f"rhythm:{r.key}",
            kind="rhythm",
            text=f"{r.title} is overdue (usually every {round(r.typical_days)} days)",
            next_fire_at=_midnight(r.last_seen + timedelta(days=round(r.typical_days)), settings),
            depends_on_source="gcal" if r.source == "calendar" else "todoist",
            link="/rhythms/overdue",
        )
        for r in get_overdue_rhythms(repo, settings, _At())
    ]


def tap_timer_promises(repo: Repository, now: datetime, settings: Settings) -> list[Promise]:
    """Tapped timers that are running or elapsed less than a day ago and not undone."""
    stmt = (
        select(TapTagRow, TapEventRow)
        .join(TapEventRow, TapEventRow.tag_id == TapTagRow.id)
        .where(
            TapEventRow.undone_at.is_(None),
            TapEventRow.due_at.is_not(None),
            TapEventRow.due_at > now - DUE_WINDOW,
        )
        .order_by(TapEventRow.due_at, TapEventRow.id)
    )
    return [
        Promise(
            key=f"tap-timer:{event.id}",
            kind="tap_timer",
            text=f"Timer: {tag.label}",
            next_fire_at=event.due_at,
            depends_on_source=None,
            link="/admin/tap/tags",
        )
        for tag, event in repo.session.execute(stmt).all()
    ]


def hub_task_promises(repo: Repository, now: datetime, settings: Settings) -> list[Promise]:
    """Todoist tasks the hub made and has not closed or snoozed."""
    rows = repo.session.scalars(
        select(HubTaskRow).where(HubTaskRow.state == "created").order_by(HubTaskRow.id)
    )
    return [
        Promise(
            key=f"hub-task:{r.key}",
            kind="hub_task",
            text=f"Todoist task the hub filed: {r.key}",
            next_fire_at=None,
            depends_on_source="todoist",
            link=None,
        )
        for r in rows
    ]


register_provider("tripwire", tripwire_promises)
register_provider("cooling_off", cooling_off_promises)
register_provider("rhythm", rhythm_promises)
register_provider("tap_timer", tap_timer_promises)
register_provider("hub_task", hub_task_promises)


# Completeness: every table with a timer-like column must feed a registered provider or carry a
# reason here (tests/unit/test_standing_orders_completeness.py).
TIMER_COLUMNS = ("due_at", "remind_at", "next_fire_at")
TIMER_TABLE_PROVIDERS: dict[str, str] = {"tap_event": "tap_timer"}
TIMER_TABLE_ALLOWLIST: dict[str, str] = {
    "standing_order_verdict": "the nightly verdict store of this registry itself, not a promise",
}
