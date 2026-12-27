"""Standing orders nightly check: is each promise still armed? (epic #1600)

Four verdicts: `armed`, `waiting_on_stale_source` (its source is stale under the usual freshness
rule), `overdue` (its time is past and it has not fired) and `orphaned` (the owning row or its
source no longer exists). The check reports only; it never repairs. The latest verdict per
promise key is stored with `since`, the moment the verdict last changed.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_source_statuses
from homeserver.sources.base import Source
from homeserver.standing_orders import Promise, list_promises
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


def run_check(repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]) -> int:
    """Check every promise, store the verdicts and return how many are stored. Caller commits."""
    now = clock.now()
    stale = {s.source: s.stale for s in get_source_statuses(repo, clock, sources)}
    promises = list_promises(repo, now, settings)
    failed_kinds = {p.kind for p in promises if p.error}
    stored = {r.key: r for r in repo.session.scalars(select(StandingOrderVerdictRow))}

    def put(p: Promise, v: str) -> None:
        row = stored.get(p.key)
        if row is None:
            row = StandingOrderVerdictRow(key=p.key, since=now)
            repo.session.add(row)
        elif row.verdict != v:
            row.since = now
        row.kind, row.text, row.link = p.kind, p.text, p.link
        row.next_fire_at, row.depends_on_source = p.next_fire_at, p.depends_on_source
        row.verdict, row.checked_at = v, now

    seen: set[str] = set()
    for p in promises:
        seen.add(p.key)
        put(p, verdict(p, stale, now))
    for key, row in stored.items():
        if key in seen or row.kind in failed_kinds:
            continue  # a provider that failed tonight says nothing about its keys
        if _owner_exists(repo, key) is False:
            if row.verdict != "orphaned":
                row.since = now
            row.verdict, row.checked_at = "orphaned", now
        else:  # fulfilled, cancelled or derived and gone: no longer a promise
            repo.session.delete(row)
    repo.session.flush()
    return len(repo.session.scalars(select(StandingOrderVerdictRow.key)).all())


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
    out.sort(key=lambda o: (o.kind, o.next_fire_at is None, o.next_fire_at or o.since, o.key))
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
