"""Dead series: the weekly job, the stored candidates and the owner's answers.

The job runs the pure rule (`dead_series.find_dead_series`) over the stored `series_instance`
records and keeps the result as a snapshot. The review shows the newest snapshot minus the series
the owner has answered since. An answer of `end` or `fortnightly` files a Todoist task; `keep`
only silences. The calendar itself is never written.
"""

import logging
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.dead_series import DeadSeries, find_dead_series, instances_from_records
from homeserver.sources.base import Record
from homeserver.store.db import OpenRepo
from homeserver.store.models import DeadSeriesSnapshotRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

SNAPSHOT_EVERY_DAYS = 6  # the job runs weekly; a snapshot younger than this is kept
LOOKBACK_DAYS = 180


def names_from_records(records: Iterable[Record]) -> dict[str, str]:
    """Series id -> the most recent non-empty title among its instance records."""
    names: dict[str, str] = {}
    for record in sorted(records, key=lambda r: r.observed_at):
        series_id = record.payload.get("series_id")
        summary = record.payload.get("summary")
        if isinstance(series_id, str) and isinstance(summary, str) and summary:
            names[series_id] = summary
    return names


def compute_candidates(repo: Repository, now: datetime) -> list[DeadSeries]:
    records = repo.list_records(
        "gcal", "series_instance", since=now - timedelta(days=LOOKBACK_DAYS)
    )
    return find_dead_series(
        instances_from_records(records),
        names_from_records(records),
        repo.series_silenced_until(),
        now,
    )


def _as_json(c: DeadSeries) -> dict[str, Any]:
    return {
        "series_id": c.series_id,
        "name": c.name,
        "bad": c.bad,
        "window": c.window,
        "last_held": c.last_held.isoformat() if c.last_held else None,
        "evidence": c.evidence,
    }


def latest_snapshot(repo: Repository) -> DeadSeriesSnapshotRow | None:
    return repo.session.scalars(
        select(DeadSeriesSnapshotRow).order_by(DeadSeriesSnapshotRow.taken_at.desc()).limit(1)
    ).first()


def take_snapshot(repo: Repository, now: datetime) -> bool:
    """Store the current candidates unless a recent snapshot exists. Caller commits."""
    snap = latest_snapshot(repo)
    if snap is not None and now - snap.taken_at < timedelta(days=SNAPSHOT_EVERY_DAYS):
        return False
    repo.session.add(
        DeadSeriesSnapshotRow(
            taken_at=now, candidates=[_as_json(c) for c in compute_candidates(repo, now)]
        )
    )
    return True


def snapshot_candidates(repo: Repository) -> list[dict[str, Any]]:
    snap = latest_snapshot(repo)
    return list(snap.candidates) if snap is not None else []


def pending(repo: Repository, now: datetime) -> list[dict[str, Any]]:
    """The newest snapshot's candidates that are not (or no longer) silenced by an answer."""
    silenced = repo.series_silenced_until()
    return [
        c
        for c in snapshot_candidates(repo)
        if not ((until := silenced.get(c["series_id"])) is not None and until > now)
    ]


def dead_series_review_rows(repo: Repository, now: datetime) -> list[dict[str, str]]:
    """The weekly review's candidates (at most two): id, name and the evidence line."""
    return [
        {"series_id": c["series_id"], "name": c["name"], "evidence": c["evidence"]}
        for c in pending(repo, now)
    ]


def task_text(answer: str, name: str) -> str | None:
    if answer == "end":
        return f"End series: {name}"
    if answer == "fortnightly":
        return f"Make series fortnightly: {name}"
    return None


def make_dead_series_job(open_repo: OpenRepo, clock: Clock) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        try:
            with open_repo() as repo:
                if take_snapshot(repo, clock.now()):
                    repo.session.commit()
        except Exception:
            logger.exception("dead series snapshot failed")

    return job
