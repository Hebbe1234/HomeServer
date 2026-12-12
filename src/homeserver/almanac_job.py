"""Yearly almanac verification: a Todoist task per entry last verified over a year ago.

The job runs every day (cheap) but only acts on entries whose `verified_on` is more than 12 months
old and for which no task exists for that `verified_on`; once the owner re-verifies an entry and
bumps `verified_on` in the file, the cycle starts again. It also stores each entry's next date and
verification day for the Hub data panel. Without a Todoist client it only records the status.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from datetime import date, timedelta
from typing import Any

import httpx

from homeserver.almanac import AlmanacError, Entry, load_almanac, next_occurrence
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.todoist.client import create_task

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(days=365)
TIMEOUT_SECONDS = 20.0

CreateTask = Callable[[str, str | None], Awaitable[str]]


def stale_entries(entries: Iterable[Entry], today: date) -> list[Entry]:
    """Entries last verified more than 12 months before `today`."""
    return [e for e in entries if today - e.verified_on > STALE_AFTER]


def make_almanac_job(
    open_repo: Callable[..., Any],
    clock: Clock,
    load: Callable[[], list[Entry]],
    create: CreateTask | None,
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        try:
            entries = await asyncio.to_thread(load)
        except (AlmanacError, OSError):
            logger.exception("almanac verification: cannot load the almanac")
            return
        today = clock.now().date()
        with open_repo() as repo:
            for e in entries:
                repo.upsert_almanac_status(e.id, next_occurrence(e, today), e.verified_on)
            repo.session.commit()
            if create is None:
                return
            done = {s.entry_key: s.task_for for s in repo.list_almanac_status()}
            for e in stale_entries(entries, today):
                if done.get(e.id) == e.verified_on:
                    continue  # a task for this verification cycle exists
                try:
                    task_id = await create(
                        f"Verify almanac entry: {e.title}",
                        f"{e.url} (last verified {e.verified_on.isoformat()})",
                    )
                except Exception:
                    logger.exception("almanac verification: task for %s failed", e.id)
                    continue  # nothing recorded, so the next run retries
                repo.set_almanac_task(e.id, task_id, e.verified_on)
                repo.session.commit()

    return job


def todoist_creator(settings: Settings) -> CreateTask | None:
    """Create inbox tasks with the configured Todoist token; None when there is none."""
    if settings.todoist_token is None:
        return None
    token = settings.todoist_token.get_secret_value()

    async def create(content: str, description: str | None) -> str:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            return await create_task(client, token, content, description)

    return create


def make_almanac_verification_job(
    settings: Settings, open_repo: Callable[..., Any], clock: Clock
) -> Callable[[], Awaitable[None]]:
    return make_almanac_job(open_repo, clock, load_almanac, todoist_creator(settings))
