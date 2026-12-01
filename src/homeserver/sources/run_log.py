"""Housekeeping for the source run log."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta

from homeserver.core.clock import Clock
from homeserver.store.db import OpenRepo

RETENTION_DAYS = 400


def make_run_prune_job(open_repo: OpenRepo, clock: Clock) -> Callable[[], Awaitable[None]]:
    """Nightly job: delete run-log rows older than RETENTION_DAYS."""

    def prune() -> None:
        with open_repo() as repo:
            repo.prune_runs(clock.now() - timedelta(days=RETENTION_DAYS))
            repo.session.commit()

    async def job() -> None:
        await asyncio.to_thread(prune)

    return job
