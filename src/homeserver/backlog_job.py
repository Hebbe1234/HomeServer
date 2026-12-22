"""Nightly backlog map sync: upsert the GitHub issues changed since the last run.

The newest stored `updated_at` is the incremental cursor, so reruns are idempotent. A GitHub
error leaves the table untouched; log lines never include the token.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from homeserver.backlog import BacklogIssue, fate_of, gist_of, kind_of, parent_of
from homeserver.core.config import Settings
from homeserver.sources.github.admin import GithubAdminClient, GithubAdminError
from homeserver.store.db import OpenRepo
from homeserver.store.models import BacklogIndexRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)


def last_sync(repo: Repository) -> datetime | None:
    """The newest GitHub `updated_at` stored so far (None on the first run)."""
    return repo.session.scalar(select(func.max(BacklogIndexRow.updated_at)))


def upsert_backlog(repo: Repository, issues: list[BacklogIssue]) -> int:
    """Upsert one row per issue number. Caller commits."""
    for issue in issues:
        values = {
            "kind": kind_of(issue.labels, issue.title),
            "state": fate_of(issue.state, issue.state_reason),
            "title": issue.title,
            "gist": gist_of(issue.body),
            "closed_at": issue.closed_at,
            "state_reason": issue.state_reason,
            "parent": parent_of(issue.body),
            "updated_at": issue.updated_at,
        }
        repo.session.execute(
            insert(BacklogIndexRow)
            .values(number=issue.number, **values)
            .on_conflict_do_update(index_elements=["number"], set_=values)
        )
    return len(issues)


def make_backlog_job(settings: Settings, open_repo: OpenRepo) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        if settings.github_token is None:
            return
        try:
            with open_repo() as repo:
                since = last_sync(repo)
            async with GithubAdminClient(
                settings.github_token.get_secret_value(), settings.github_repo
            ) as client:
                issues = await client.list_all_issues(since)
        except GithubAdminError as exc:
            logger.warning("backlog sync skipped, github failed: %s", exc)
            return
        except Exception:
            logger.error("backlog sync skipped, unexpected failure reading github")
            return
        try:
            with open_repo() as repo:
                upsert_backlog(repo, issues)
                repo.session.commit()
        except Exception:
            logger.exception("backlog sync failed to store rows")

    return job
