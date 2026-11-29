"""One-off calendar history backfill: `homeserver backfill-calendar --years 2`.

Pages through past events (recurring ones expanded) and stores one `event_history` record per
event occurrence. The external id is the Google event id plus its start, so running it again
upserts the same rows instead of duplicating them. The daily `gcal` snapshot source is untouched.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta

import httpx

from homeserver.core.config import Settings, get_settings
from homeserver.sources.base import Record
from homeserver.sources.gcal.client import (
    BACKFILL_MAX_PAGES,
    TIMEOUT_SECONDS,
    GcalEvent,
    GcalFetchError,
    fetch_events,
    refresh_access_token,
)
from homeserver.store.db import OpenRepo, make_engine, make_open_repo

SOURCE = "gcal"
HISTORY_KIND = "event_history"
GOOGLE_PROVIDER = "google"
DAYS_PER_YEAR = 365


def history_record(event: GcalEvent) -> Record:
    if event.all_day:
        observed_at = datetime.combine(date.fromisoformat(event.start), time(0), tzinfo=UTC)
    else:
        observed_at = datetime.fromisoformat(event.start)
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
    return Record(
        source=SOURCE,
        kind=HISTORY_KIND,
        external_id=f"{event.id}@{event.start}",
        payload=asdict(event),
        observed_at=observed_at,
    )


async def backfill(
    open_repo: OpenRepo,
    settings: Settings,
    years: int,
    now: datetime,
    client: httpx.AsyncClient,
) -> int:
    """Store the past `years` years of events; returns how many occurrences were upserted."""
    if settings.google_client_id is None or settings.google_client_secret is None:
        raise GcalFetchError("google client id/secret are not configured")
    with open_repo() as repo:
        token = repo.get_oauth_token(GOOGLE_PROVIDER)
    if token is None:
        raise GcalFetchError("no google refresh token stored; run the consent flow first")
    access_token = await refresh_access_token(
        client,
        settings.google_client_id,
        settings.google_client_secret.get_secret_value(),
        token.refresh_token,
    )
    events = await fetch_events(
        client,
        access_token,
        now,
        0,
        time_min=now - timedelta(days=DAYS_PER_YEAR * years),
        time_max=now,
        max_pages=BACKFILL_MAX_PAGES,
    )
    records = [history_record(e) for e in events]
    with open_repo() as repo:
        for record in records:
            repo.upsert_record(record)
        repo.session.commit()
    return len(records)


async def run(years: int) -> int:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            count = await backfill(
                make_open_repo(engine), settings, years, datetime.now(UTC), client
            )
    except GcalFetchError as exc:
        print(f"backfill failed: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(f"stored {count} calendar events")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="homeserver backfill-calendar")
    parser.add_argument("--years", type=int, default=2)
    args = parser.parse_args(argv)
    if args.years < 1:
        print("--years must be at least 1", file=sys.stderr)
        return 2
    return asyncio.run(run(args.years))
