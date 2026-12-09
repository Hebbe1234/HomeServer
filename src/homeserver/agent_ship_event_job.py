"""Daily collector of what the agents shipped: merged PRs, closed and created issues.

Reuses the ship clock's GitHub fact-gathering. Rows hold kind, number, timestamp and the
needs-human flag only (no titles or text). Upserted by (kind, number), so re-runs are idempotent;
rows older than 400 days are pruned. A failed run keeps the old rows and logs without the token.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.ship_clock import ShipFacts
from homeserver.ship_clock_job import record_run
from homeserver.sources.github.admin import GithubAdminClient, GithubAdminError
from homeserver.store.db import OpenRepo
from homeserver.store.models import AgentShipEventRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

COLLECT_DAYS = 60
RETAIN_DAYS = 400


@dataclass(frozen=True)
class ShipEvent:
    kind: str
    number: int
    occurred_at: datetime
    needs_human: bool


def events_from_facts(facts: ShipFacts, since: datetime) -> list[ShipEvent]:
    """Events inside the window; PRs without a number are skipped."""
    out = [
        ShipEvent("merged_pr", p.number, p.merged_at, False)
        for p in facts.merged
        if p.number and p.merged_at >= since
    ]
    out += [
        ShipEvent("closed_issue", c.number, c.closed_at, c.needs_human)
        for c in facts.closed
        if c.closed_at >= since
    ]
    out += [
        ShipEvent("created_issue", c.number, c.created_at, c.needs_human)
        for c in facts.created
        if c.created_at >= since
    ]
    return out


def store_events(repo: Repository, events: list[ShipEvent], now: datetime) -> None:
    """Upsert the events and prune old rows. Caller commits."""
    for e in events:
        values = {"occurred_at": e.occurred_at, "needs_human": e.needs_human}
        repo.session.execute(
            insert(AgentShipEventRow)
            .values(kind=e.kind, number=e.number, **values)
            .on_conflict_do_update(index_elements=["kind", "number"], set_=values)
        )
    repo.session.execute(
        delete(AgentShipEventRow).where(
            AgentShipEventRow.occurred_at < now - timedelta(days=RETAIN_DAYS)
        )
    )


def make_agent_ship_event_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        if settings.github_token is None:
            return
        now = clock.now()
        since = now - timedelta(days=COLLECT_DAYS)
        error: str | None = None
        events: list[ShipEvent] | None = None
        try:
            async with GithubAdminClient(
                settings.github_token.get_secret_value(), settings.github_repo
            ) as client:
                facts = await client.ship_facts(since)
            events = events_from_facts(facts, since)
        except GithubAdminError as exc:
            error = str(exc)[:200]
            logger.warning("agent ship events skipped, github failed: %s", exc)
        except Exception:
            error = "unexpected github failure"
            logger.error("agent ship events skipped, unexpected github failure")
        try:
            with open_repo() as repo:
                if events is not None:
                    store_events(repo, events, now)
                record_run(repo, clock, error)
                repo.session.commit()
        except Exception:
            logger.exception("agent ship events failed to store rows")

    return job
