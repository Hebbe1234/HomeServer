"""Daily job that stores the lumpy-month projection so Grafana can chart it (#1620).

One `lumps/projection` record per coming month with month, expected, low and high only: no
categories, no transactions. The projection itself is computed on demand by `get_lumps`.
"""

import logging
from collections.abc import Awaitable, Callable

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_lumps
from homeserver.sources.base import Record
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)


def store_projection(repo: Repository, settings: Settings, clock: Clock) -> int:
    """Upsert the projected months of the current projection; returns how many. Caller commits."""
    result = get_lumps(repo, settings, clock)
    now = clock.now()
    for m in result.months:
        payload = {"month": m.month, "expected": m.expected, "low": m.low, "high": m.high}
        repo.upsert_record(Record("lumps", "projection", m.month, payload, now))
    return len(result.months)


def make_lumps_job(
    open_repo: OpenRepo, settings: Settings, clock: Clock
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        try:
            with open_repo() as repo:
                if store_projection(repo, settings, clock):
                    repo.session.commit()
        except Exception:
            logger.exception("lumps projection failed")

    return job
