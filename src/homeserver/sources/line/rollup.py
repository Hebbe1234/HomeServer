"""Daily retention for the line probes: probes older than 7 days become `hourly` records (per
target and hour: count, failures, median and p95 latency) and are deleted; hourly records are
kept 90 days.

Only whole hours are rolled up (the cutoff is floored to the hour), so a re-run never sees a
half-rolled hour, and an hour that already has no raw probes is never rewritten: running the
job again changes nothing.
"""

import asyncio
import math
import statistics
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import timedelta

from homeserver.core.clock import Clock
from homeserver.sources.base import Record
from homeserver.sources.line.source import SOURCE
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

KIND_PROBE = "probe"
KIND_HOURLY = "hourly"
RAW_RETENTION_DAYS = 7
HOURLY_RETENTION_DAYS = 90
KIND_DOWNLOAD = "download"
DOWNLOAD_RETENTION_DAYS = 365  # one small record a night


def p95(values: list[float]) -> float | None:
    """Nearest-rank 95th percentile; None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def rollup_hours(probes: list[Record]) -> list[Record]:
    """One `hourly` record per target and hour of the given probe records."""
    groups: dict[tuple[str, str], list[Record]] = defaultdict(list)
    for r in probes:
        target = r.payload.get("target")
        if not isinstance(target, str):
            continue
        hour = r.observed_at.replace(minute=0, second=0, microsecond=0)
        groups[(target, hour.isoformat())].append(r)
    out = []
    for (target, hour_iso), rows in sorted(groups.items()):
        latencies = [
            float(r.payload["latency_ms"])
            for r in rows
            if r.payload.get("ok") and r.payload.get("latency_ms") is not None
        ]
        payload = {
            "target": target,
            "hour": hour_iso,
            "count": len(rows),
            "failures": sum(1 for r in rows if not r.payload.get("ok")),
            "median_ms": round(statistics.median(latencies), 2) if latencies else None,
            "p95_ms": p95(latencies),
        }
        out.append(
            Record(
                SOURCE,
                KIND_HOURLY,
                f"{target}@{hour_iso}",
                payload,
                rows[0].observed_at.replace(minute=0, second=0, microsecond=0),
            )
        )
    return out


def run_rollup(repo: Repository, clock: Clock) -> None:
    """Roll up and prune inside the caller's transaction (the caller commits)."""
    now = clock.now()
    cutoff = (now - timedelta(days=RAW_RETENTION_DAYS)).replace(minute=0, second=0, microsecond=0)
    for record in rollup_hours(repo.list_records_before(SOURCE, KIND_PROBE, cutoff)):
        repo.upsert_record(record)
    repo.delete_records_before(SOURCE, KIND_PROBE, cutoff)
    repo.delete_records_before(SOURCE, KIND_HOURLY, now - timedelta(days=HOURLY_RETENTION_DAYS))
    repo.delete_records_before(SOURCE, KIND_DOWNLOAD, now - timedelta(days=DOWNLOAD_RETENTION_DAYS))


def make_line_rollup_job(open_repo: OpenRepo, clock: Clock) -> Callable[[], Awaitable[None]]:
    def rollup() -> None:
        with open_repo() as repo:
            run_rollup(repo, clock)
            repo.session.commit()  # a failure above leaves the session uncommitted: no change

    async def job() -> None:
        await asyncio.to_thread(rollup)

    return job
