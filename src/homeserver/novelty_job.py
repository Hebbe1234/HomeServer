"""Rut detector job: snapshot the per-domain novelty index for the current week.

It runs nightly and upserts the row of the current Monday-Sunday week, so the week's final row
reflects its last run and a missed night heals itself.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.novelty import PRIOR_DAYS, WINDOW_DAYS, normalise_key, novelty_scores
from homeserver.sources.base import Record
from homeserver.store.db import OpenRepo
from homeserver.store.models import NoveltySnapshotRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

Items = list[tuple[date, str]]


def _calendar(r: Record) -> list[str]:
    return [str(r.payload.get("summary") or "")]


def _film(r: Record) -> list[str]:
    return [f"{r.payload.get('title') or ''} {r.payload.get('year') or ''}"]


def _book(r: Record) -> list[str]:
    authors: Any = r.payload.get("authors") or []
    return [str(a) for a in authors] if isinstance(authors, list) else []


def _activity(r: Record) -> list[str]:
    return [str(r.payload.get("name") or "")]


# domain -> (source, kind, keys of one record)
DOMAINS: dict[str, tuple[str, str, Callable[[Record], list[str]]]] = {
    "calendar": ("gcal", "event_history", _calendar),
    "films": ("letterboxd", "film_watch", _film),
    "books": ("storygraph", "book", _book),
    "activities": ("garmin", "activity", _activity),
}


def collect_items(repo: Repository, tz: ZoneInfo, today: date) -> dict[str, Items]:
    """Per domain, (local day, raw key) for everything inside the window and the prior period."""
    start = datetime.combine(
        today - timedelta(days=WINDOW_DAYS + PRIOR_DAYS), datetime.min.time(), tzinfo=tz
    )
    out: dict[str, Items] = {}
    for domain, (source, kind, keys) in DOMAINS.items():
        out[domain] = [
            (r.observed_at.astimezone(tz).date(), key)
            for r in repo.list_records(source, kind, since=start)
            for key in keys(r)
            if normalise_key(key)
        ]
    return out


def snapshot_novelty(repo: Repository, settings: Settings, clock: Clock) -> int:
    """Upsert this week's row for every scorable domain; returns how many. Caller commits."""
    tz = ZoneInfo(settings.timezone)
    today = clock.now().astimezone(tz).date()
    week_start = today - timedelta(days=today.weekday())
    scores = novelty_scores(collect_items(repo, tz, today), today)
    for domain, score in scores.items():
        values = {"index": score.index, "new": score.new, "distinct": score.distinct}
        repo.session.execute(
            insert(NoveltySnapshotRow)
            .values(week_start=week_start, domain=domain, **values)
            .on_conflict_do_update(index_elements=["week_start", "domain"], set_=values)
        )
    return len(scores)


def make_novelty_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            snapshot_novelty(repo, settings, clock)
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("novelty snapshot failed")

    return job
