"""Nightly gap healer: re-fetch days with no data from sources that can serve their history.

For each replayable source with an optional `backfill(start, end)`, take the `missing` local
days of the last `gap_backfill_days` (today excluded), fetch the window they span, store the
records atomically and log one run per healed day flagged `backfill` (which makes the day
count as complete, so a second night finds nothing to do). A failure is logged as one failed
backfill run and not retried until the next night. Sources without `backfill`, and sources
whose past is gone for good, are skipped.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.gaps import Run, coverage, expected_per_day
from homeserver.sources.base import Source, error_text, is_replayable
from homeserver.store.db import OpenRepo

logger = logging.getLogger(__name__)


def _missing_days(
    source: Source, open_repo: OpenRepo, settings: Settings, now: datetime
) -> tuple[ZoneInfo, list[date]]:
    tz = ZoneInfo(settings.timezone)
    days = settings.gap_backfill_days + 1  # + today, which is never healed
    since = (now - timedelta(days=days + 1)).astimezone(tz)
    with open_repo() as repo:
        runs = [Run(r.started_at, r.ok, r.backfill) for r in repo.list_runs(source.name, since)]
    cov = coverage(runs, expected_per_day(source.interval_minutes), days, tz, now, replayable=True)
    today = now.astimezone(tz).date()
    return tz, [d.day for d in cov if d.state == "missing" and d.day != today]


async def heal_source(source: Source, open_repo: OpenRepo, settings: Settings, clock: Clock) -> int:
    """Heal one source; returns the number of days filled. Never raises."""
    backfill = getattr(source, "backfill", None)
    if backfill is None or not is_replayable(source) or settings.gap_backfill_days <= 0:
        return 0
    now = clock.now()
    try:
        tz, missing = await asyncio.to_thread(_missing_days, source, open_repo, settings, now)
    except Exception:
        logger.exception("gap healer: could not read coverage of %s", source.name)
        return 0
    if not missing:
        return 0

    def bounds(day: date) -> tuple[datetime, datetime]:
        lo = datetime.combine(day, time.min, tzinfo=tz).astimezone(UTC)
        hi = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
        return lo, hi

    start, end = bounds(missing[0])[0], bounds(missing[-1])[1]

    def store_error(exc: Exception) -> None:
        with open_repo() as repo:
            repo.add_run(source.name, now, False, 0, error_text(exc), backfill=True)
            repo.session.commit()

    try:
        records = await backfill(start, end)
    except Exception as exc:
        logger.exception("gap healer: backfill of %s failed", source.name)
        try:
            await asyncio.to_thread(store_error, exc)
        except Exception:
            logger.exception("gap healer: could not record the failure of %s", source.name)
        return 0

    def store() -> int:
        with open_repo() as repo:
            for record in records:
                repo.upsert_record(record)
            healed = 0
            for day in missing:
                lo, hi = bounds(day)
                n = sum(1 for r in records if lo <= r.observed_at < hi)
                if n > 0:  # a day the source has nothing for stays missing
                    repo.add_run(source.name, lo, True, n, None, backfill=True)
                    healed += 1
            repo.session.commit()
            return healed

    try:
        healed = await asyncio.to_thread(store)
    except Exception as exc:
        logger.exception("gap healer: could not store the backfill of %s", source.name)
        try:
            await asyncio.to_thread(store_error, exc)
        except Exception:
            logger.exception("gap healer: could not record the failure of %s", source.name)
        return 0
    logger.info(
        "gap healer: %s healed %d of %d missing days (%d records)",
        source.name,
        healed,
        len(missing),
        len(records),
    )
    return healed


def make_gap_healer_job(
    settings: Settings,
    open_repo: OpenRepo,
    clock: Clock,
    sources: Callable[[], list[Source]],
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        for source in sources():
            await heal_source(source, open_repo, settings, clock)

    return job
