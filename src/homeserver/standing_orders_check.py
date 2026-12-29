"""Standing orders nightly check: is each promise still armed? (epic #1600)

Four verdicts: `armed`, `waiting_on_stale_source` (its source is stale under the usual freshness
rule), `overdue` (its time is past and it has not fired) and `orphaned` (the owning row or its
source no longer exists). The check reports only; it never repairs. The latest verdict per
promise key is stored with `since`, the moment the verdict last changed. The API and MCP do not
serve the stored rows: they evaluate the promises on each read, so an answer given today shows at
once. Only rhythms are read from the stored rows, because finding them replays the task history.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_source_statuses
from homeserver.sources.base import Source
from homeserver.standing_orders import ERROR_KIND_PREFIX, Promise, Provider, list_promises
from homeserver.store.db import OpenRepo
from homeserver.store.models import (
    CoolingItemRow,
    HubTaskRow,
    StandingOrderVerdictRow,
    TapEventRow,
    TripwireRow,
)
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

Verdict = Literal["armed", "waiting_on_stale_source", "overdue", "orphaned"]

# Kinds whose promise only exists once its time has passed: a past time means it is firing.
ALREADY_FIRING_KINDS = frozenset({"rhythm"})


def verdict(promise: Promise, source_stale: Mapping[str, bool], now: datetime) -> Verdict:
    """`source_stale` maps each existing source to whether it is stale; absent means gone."""
    if promise.error:
        return "orphaned"
    source = promise.depends_on_source
    if source is not None:
        if source not in source_stale:
            return "orphaned"
        if source_stale[source]:
            return "waiting_on_stale_source"
    if (
        promise.next_fire_at is not None
        and promise.next_fire_at < now
        and promise.kind not in ALREADY_FIRING_KINDS
    ):
        return "overdue"
    return "armed"


def _owner_exists(repo: Repository, key: str) -> bool | None:
    """Does the row behind `key` still exist? None for kinds without an owning row."""
    kind, _, ident = key.partition(":")
    session = repo.session
    if kind in ("tripwire", "cooling-off", "tap-timer") and ident.isdigit():
        model = {"tripwire": TripwireRow, "cooling-off": CoolingItemRow, "tap-timer": TapEventRow}[
            kind
        ]
        return session.get(model, int(ident)) is not None
    if kind == "hub-task":
        return session.scalar(select(HubTaskRow.id).where(HubTaskRow.key == ident)) is not None
    return None


@dataclass(frozen=True)
class StandingOrder:
    key: str
    kind: str
    text: str
    link: str | None
    next_fire_at: datetime | None
    depends_on_source: str | None
    verdict: str
    since: datetime
    checked_at: datetime


def stored_rhythm_promises(repo: Repository, now: datetime, settings: Settings) -> list[Promise]:
    """The rhythms of the last nightly check, minus those muted or restarted since."""
    muted = repo.list_muted_rhythms()
    restarted = {
        o.item_id: o.resolved_at
        for o in repo.list_fresh_start_offers()
        if o.item_kind == "rhythm" and o.status == "restarted" and o.resolved_at is not None
    }
    found = []
    for o in list_standing_orders(repo):
        if o.kind != "rhythm":
            continue
        ident = o.key.partition(":")[2]
        at = restarted.get(ident)
        if ident in muted or (at is not None and at > o.checked_at):
            continue
        found.append(
            Promise(
                key=o.key,
                kind=o.kind,
                text=o.text,
                next_fire_at=o.next_fire_at,
                depends_on_source=o.depends_on_source,
                link=o.link,
                error=o.key.startswith(f"{ERROR_KIND_PREFIX}:"),
            )
        )
    return found


# Providers too slow to run while a page waits: reads use these instead.
READ_PROVIDERS: Mapping[str, Provider] = {"rhythm": stored_rhythm_promises}


def current_standing_orders(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    sources: Sequence[Source],
    instead: Mapping[str, Provider] | None = None,
) -> list[StandingOrder]:
    """Every promise as it stands right now, sorted; reads only.

    Pass READ_PROVIDERS as `instead` when somebody is waiting for the answer.
    `since` comes from the stored verdict while the verdict is unchanged, else it is now.
    """
    now = clock.now()
    stale = {s.source: s.stale for s in get_source_statuses(repo, clock, sources)}
    promises = list_promises(repo, now, settings, instead)
    failed_kinds = {p.kind for p in promises if p.error}
    stored = {o.key: o for o in list_standing_orders(repo)}

    def since(key: str, v: str) -> datetime:
        old = stored.get(key)
        return old.since if old is not None and old.verdict == v else now

    out: list[StandingOrder] = []
    for p in promises:
        v = verdict(p, stale, now)
        out.append(
            StandingOrder(
                key=p.key,
                kind=p.kind,
                text=p.text,
                link=p.link,
                next_fire_at=p.next_fire_at,
                depends_on_source=p.depends_on_source,
                verdict=v,
                since=since(p.key, v),
                checked_at=now,
            )
        )
    seen = {p.key for p in promises}
    for key, old in stored.items():
        if key in seen:
            continue
        if old.kind in failed_kinds:
            out.append(old)  # a provider that fails now says nothing about its keys
        elif _owner_exists(repo, key) is False:
            out.append(
                replace(old, verdict="orphaned", since=since(key, "orphaned"), checked_at=now)
            )
        # else fulfilled, cancelled or derived and gone: no longer a promise
    out.sort(key=_order)
    return out


def run_check(repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]) -> int:
    """Check every promise, store the verdicts and return how many are stored. Caller commits."""
    orders = current_standing_orders(repo, settings, clock, sources)
    rows = {r.key: r for r in repo.session.scalars(select(StandingOrderVerdictRow))}
    for o in orders:
        row = rows.pop(o.key, None)
        if row is None:
            row = StandingOrderVerdictRow(key=o.key)
            repo.session.add(row)
        row.kind, row.text, row.link = o.kind, o.text, o.link
        row.next_fire_at, row.depends_on_source = o.next_fire_at, o.depends_on_source
        row.verdict, row.since, row.checked_at = o.verdict, o.since, o.checked_at
    for gone in rows.values():
        repo.session.delete(gone)
    repo.session.flush()
    return len(orders)


def _order(o: StandingOrder) -> tuple[str, bool, datetime, str]:
    return (o.kind, o.next_fire_at is None, o.next_fire_at or o.since, o.key)


def list_standing_orders(repo: Repository) -> list[StandingOrder]:
    """The stored verdicts, by kind then soonest first (those without a time last)."""
    rows = repo.session.scalars(select(StandingOrderVerdictRow)).all()
    out = [
        StandingOrder(
            r.key,
            r.kind,
            r.text,
            r.link,
            r.next_fire_at,
            r.depends_on_source,
            r.verdict,
            r.since,
            r.checked_at,
        )
        for r in rows
    ]
    out.sort(key=_order)
    return out


def make_standing_orders_job(
    settings: Settings,
    open_repo: OpenRepo,
    clock: Clock,
    sources: Callable[[], Sequence[Source]],
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            run_check(repo, settings, clock, sources())
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("standing orders check failed")

    return job
