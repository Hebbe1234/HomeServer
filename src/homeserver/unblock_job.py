"""Unblock desk: the Sunday job that stores one weekly sample (counts only, never titles).

The record `unblock / weekly` (keyed by ISO week, so a re-run overwrites it) holds how many
owner items are open, their total estimated minutes, the oldest age in days and how many were
closed through the desk in the past seven days.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.shipped_job import week_key
from homeserver.sources.base import Record
from homeserver.sources.github.admin import GithubAdminClient, GithubAdminError
from homeserver.store.db import OpenRepo
from homeserver.store.models import AdminAuditRow
from homeserver.store.repo import Repository
from homeserver.unblock import UnblockItem, build_items

logger = logging.getLogger(__name__)

SOURCE = "unblock"
KIND = "weekly"
AUDIT_ACTION = "unblock-done"  # written by POST /unblock/{number}/done
SUNDAY = 6


def weekly_sample(items: Sequence[UnblockItem], closed: int) -> dict[str, int]:
    """The stored payload: numbers only, no issue titles or numbers."""
    return {
        "count": len(items),
        "minutes": sum(i.minutes for i in items),
        "oldest_days": max((i.age_days for i in items), default=0),
        "closed": closed,
    }


def closed_via_desk(repo: Repository, since: datetime) -> int:
    return int(
        repo.session.scalar(
            select(func.count())
            .select_from(AdminAuditRow)
            .where(AdminAuditRow.action == AUDIT_ACTION, AdminAuditRow.at >= since)
        )
        or 0
    )


def make_unblock_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        now = clock.now()
        today = now.astimezone(ZoneInfo(settings.timezone)).date()
        if settings.github_token is None or today.weekday() != SUNDAY:
            return
        try:
            async with GithubAdminClient(
                settings.github_token.get_secret_value(), settings.github_repo
            ) as client:
                owner_items = await client.list_needs_human()
                all_open = await client.list_open_issues()
        except GithubAdminError as exc:
            logger.warning("unblock weekly sample skipped: %s", exc)
            return
        items = build_items(owner_items, all_open, now)

        def store() -> None:
            with open_repo() as repo:
                closed = closed_via_desk(repo, now - timedelta(days=7))
                repo.upsert_record(
                    Record(SOURCE, KIND, week_key(today), weekly_sample(items, closed), now)
                )
                repo.session.commit()

        try:
            await asyncio.to_thread(store)
        except Exception:
            logger.exception("unblock weekly sample failed")

    return job
