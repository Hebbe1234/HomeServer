"""Nightly taste ledger refresh: fetch every idea issue and upsert taste_decision rows.

GitHub errors leave the old rows untouched; log lines never include the token. `struck` is owner
state and is never overwritten by a refresh.
"""

import logging
from collections.abc import Awaitable, Callable

from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.github.admin import GithubAdminClient, GithubAdminError
from homeserver.store.db import OpenRepo
from homeserver.store.models import TasteDecisionRow
from homeserver.store.repo import Repository
from homeserver.taste import (
    TasteIssue,
    classify_outcome,
    days_waited,
    decided_at,
    tag_themes,
)

logger = logging.getLogger(__name__)


def upsert_taste(repo: Repository, issues: list[TasteIssue], clock: Clock) -> int:
    """Upsert one row per issue number, preserving `struck`. Caller commits."""
    now = clock.now()
    for issue in issues:
        values = {
            "title": issue.title,
            "outcome": classify_outcome(issue),
            "themes": tag_themes(issue.title, issue.body),
            "created_at": issue.created_at,
            "decided_at": decided_at(issue),
            "days_waited": days_waited(issue, now),
            "owner_quote": issue.owner_quote,
            "refreshed_at": now,
        }
        repo.session.execute(
            insert(TasteDecisionRow)
            .values(issue_number=issue.number, **values)
            .on_conflict_do_update(index_elements=["issue_number"], set_=values)
        )
    return len(issues)


def make_taste_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        if settings.github_token is None:
            return
        owner = settings.github_repo.split("/")[0]
        try:
            async with GithubAdminClient(
                settings.github_token.get_secret_value(), settings.github_repo
            ) as client:
                issues = await client.list_taste_issues(owner)
        except GithubAdminError as exc:
            logger.warning("taste refresh skipped, github failed: %s", exc)
            return
        except Exception:
            logger.error("taste refresh skipped, unexpected github failure")
            return
        try:
            with open_repo() as repo:
                upsert_taste(repo, issues, clock)
                repo.session.commit()
        except Exception:
            logger.exception("taste refresh failed to store rows")

    return job
