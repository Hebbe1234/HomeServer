"""Daily ship-clock collector: store today's sample, or record a failed run and keep the old ones.

Re-running on the same day overwrites that day's row, so the job is idempotent. Log and run-log
lines never include the token or GitHub response bodies.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta

from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.ship_clock import WINDOW_DAYS, ShipSample, compute_sample
from homeserver.sources.github.admin import GithubAdminClient, GithubAdminError
from homeserver.store.db import OpenRepo
from homeserver.store.models import ShipRunRow, ShipSampleRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)


def upsert_sample(repo: Repository, sample: ShipSample, clock: Clock) -> None:
    """One row per day. Caller commits."""
    values = {
        "closed_agent": sample.closed_agent,
        "closed_human": sample.closed_human,
        "median_merge_hours": sample.median_merge_hours,
        "median_start_hours": sample.median_start_hours,
        "queue_length": sample.queue_length,
        "stalled_human": sample.stalled_human,
        "avg_children": sample.avg_children,
        "sampled_at": clock.now(),
    }
    repo.session.execute(
        insert(ShipSampleRow)
        .values(sample_date=sample.sample_date, **values)
        .on_conflict_do_update(index_elements=["sample_date"], set_=values)
    )


def record_run(repo: Repository, clock: Clock, error: str | None) -> None:
    repo.session.add(ShipRunRow(started_at=clock.now(), ok=error is None, error=error))


def make_ship_clock_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        if settings.github_token is None:
            return
        now = clock.now()
        error: str | None = None
        sample: ShipSample | None = None
        try:
            async with GithubAdminClient(
                settings.github_token.get_secret_value(), settings.github_repo
            ) as client:
                facts = await client.ship_facts(now - timedelta(days=WINDOW_DAYS))
            sample = compute_sample(facts, now)
        except GithubAdminError as exc:
            error = str(exc)[:200]
            logger.warning("ship clock skipped, github failed: %s", exc)
        except Exception:
            error = "unexpected github failure"
            logger.error("ship clock skipped, unexpected github failure")
        try:
            with open_repo() as repo:
                if sample is not None:
                    upsert_sample(repo, sample, clock)
                record_run(repo, clock, error)
                repo.session.commit()
        except Exception:
            logger.exception("ship clock failed to store rows")

    return job
