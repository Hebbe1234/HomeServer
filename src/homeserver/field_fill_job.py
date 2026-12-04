"""Quiet failure sentinel job: write yesterday's per-source field fill counts.

Runs nightly. For every registered extractor it counts, over the records observed on the previous
local day, how many units had the field filled, and upserts one `field_fill` row. Extractors with
no units that day write nothing, and re-running a day overwrites its rows. Each run is logged in
the source run log under the name `field_fill`.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.field_extractors import EXTRACTORS, tally
from homeserver.store.db import OpenRepo
from homeserver.store.models import FieldFillRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

SOURCE = "field_fill"


def fill_fields(repo: Repository, settings: Settings, clock: Clock) -> int:
    """Upsert yesterday's rows (local day); returns how many. Caller commits."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    day = now.astimezone(tz).date() - timedelta(days=1)
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    written = 0
    for ex in EXTRACTORS:
        filled, total = tally(ex, repo.list_records_between(ex.source, ex.kind, start, end))
        if total == 0:
            continue
        values = {"filled": filled, "total": total}
        repo.session.execute(
            insert(FieldFillRow)
            .values(source=ex.source, field=ex.field, day=day, **values)
            .on_conflict_do_update(index_elements=["source", "field", "day"], set_=values)
        )
        written += 1
    repo.add_run(SOURCE, now, True, written, None)
    return written


def make_field_fill_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            fill_fields(repo, settings, clock)
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception as exc:
            logger.exception("field fill failed")
            with open_repo() as repo:
                repo.add_run(SOURCE, clock.now(), False, 0, str(exc)[:500])
                repo.session.commit()

    return job
