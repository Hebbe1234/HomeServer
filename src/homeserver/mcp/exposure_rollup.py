"""Exposure ledger housekeeping: nightly rollup per day, token and tool, then the raw-row purge."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta

from homeserver.core.clock import Clock
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

RETENTION_DAYS = 180
OVERLAP_DAYS = 1  # days before the last rolled-up one are rebuilt too (late rows, reruns)


def run_exposure_rollup(repo: Repository, clock: Clock) -> None:
    """Roll up the raw rows, remember first-seen pairs, then purge raw rows past retention.

    Safe to run any number of times. Rollup comes first, so nothing is purged unrolled.
    """
    now = clock.now()
    last = repo.last_mcp_rollup_day()
    if last is not None:
        since_day = last - timedelta(days=OVERLAP_DAYS)
    else:
        earliest = repo.earliest_mcp_call()
        since_day = (earliest or now).date()
    repo.rollup_mcp_calls(since_day)
    repo.record_mcp_pairs()
    repo.purge_mcp_calls(now - timedelta(days=RETENTION_DAYS))


def make_exposure_job(open_repo: OpenRepo, clock: Clock) -> Callable[[], Awaitable[None]]:
    def run() -> None:
        with open_repo() as repo:
            run_exposure_rollup(repo, clock)
            repo.session.commit()

    async def job() -> None:
        await asyncio.to_thread(run)

    return job
