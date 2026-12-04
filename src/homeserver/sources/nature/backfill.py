"""One-off baseline backfill: `homeserver backfill-nature --years 3`.

For the same ISO weeks of each of the previous years it asks GBIF how many birds of each species
were logged near home and stores one `species_week_baseline` record per species and week. The
record id is species plus year-week, so running it again upserts the same rows. Requests are
spaced out (one per week) to stay polite to GBIF; the daily `nature` source is untouched.
"""

import argparse
import asyncio
import logging
import sys
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, date, datetime, timedelta

import httpx

from homeserver.core.config import get_settings
from homeserver.sources.base import Record
from homeserver.sources.nature.client import (
    TIMEOUT_SECONDS,
    NatureFetchError,
    Occurrence,
    fetch_occurrences,
)
from homeserver.store.db import OpenRepo, make_engine, make_open_repo

logger = logging.getLogger(__name__)

SOURCE = "nature"
BASELINE_KIND = "species_week_baseline"
DEFAULT_YEARS = 3
WEEKS_BACK = 10  # the season check looks 8 weeks before the two-week window
WEEKS_AHEAD = 2
PAUSE_SECONDS = 1.0
MAX_ISO_WEEK = 52  # week 53 does not exist every year; it is skipped

Fetch = Callable[[date, date], Awaitable[list[Occurrence]]]
Sleep = Callable[[float], Awaitable[None]]


def week_range(today: date) -> tuple[int, int]:
    """First and last ISO week number to backfill: the weeks around now, kept inside 1..52."""
    week = today.isocalendar().week
    return max(1, week - WEEKS_BACK), min(MAX_ISO_WEEK, week + WEEKS_AHEAD)


def baseline_records(year: int, week: int, found: list[Occurrence]) -> list[Record]:
    monday = date.fromisocalendar(year, week, 1)
    counts = Counter(o.species for o in found)
    return [
        Record(
            source=SOURCE,
            kind=BASELINE_KIND,
            external_id=f"{species}-{year}-W{week:02d}",
            payload={"species": species, "year": year, "week": week, "count": count},
            observed_at=datetime(monday.year, monday.month, monday.day, tzinfo=UTC),
        )
        for species, count in sorted(counts.items())
    ]


async def backfill(
    open_repo: OpenRepo,
    fetch: Fetch,
    today: date,
    years: int = DEFAULT_YEARS,
    weeks: tuple[int, int] | None = None,
    pause_seconds: float = PAUSE_SECONDS,
    sleep: Sleep = asyncio.sleep,
) -> int:
    """Store the baseline; returns how many species-week records were upserted. Each week is
    committed on its own, so an interrupted run keeps what it has and a re-run fills the rest."""
    first, last = weeks or week_range(today)
    stored = 0
    first_request = True
    for year in range(today.year - years, today.year):
        for week in range(first, last + 1):
            if not first_request:
                await sleep(pause_seconds)
            first_request = False
            monday = date.fromisocalendar(year, week, 1)
            found = await fetch(monday, monday + timedelta(days=6))
            records = baseline_records(year, week, found)
            with open_repo() as repo:
                for record in records:
                    repo.upsert_record(record)
                repo.session.commit()
            stored += len(records)
    return stored


async def run(years: int) -> int:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:

            async def fetch(start: date, end: date) -> list[Occurrence]:
                return await fetch_occurrences(
                    client,
                    settings.home_lat,
                    settings.home_lon,
                    settings.nature_radius_km,
                    start,
                    end,
                )

            count = await backfill(make_open_repo(engine), fetch, datetime.now(UTC).date(), years)
    except NatureFetchError as exc:
        print(f"backfill failed: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(f"stored {count} species-week baseline records")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="homeserver backfill-nature")
    parser.add_argument("--years", type=int, default=DEFAULT_YEARS)
    args = parser.parse_args(argv)
    if args.years < 1:
        print("--years must be at least 1", file=sys.stderr)
        return 2
    return asyncio.run(run(args.years))
