"""The Edition: daily build job and the read side (snapshot per local date).

The job reads the recent headline records, builds the edition (Slow Saturday on Saturdays) and
stores it under the local date. The first snapshot of a date wins, so every later read and any
re-run the same day return the identical edition.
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
from homeserver.edition import Edition, FeedItem, build_edition
from homeserver.store.db import OpenRepo
from homeserver.store.models import EditionSnapshotRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

LOOKBACK = timedelta(days=7)  # Slow Saturday needs stories at least 3 days old
LOCAL_OUTLETS = frozenset({"Nordjyske"})
SATURDAY = 5


def _feed_items(repo: Repository, now: datetime) -> list[FeedItem]:
    items = []
    for r in repo.list_records("edition", "headline", since=now - LOOKBACK):
        p = r.payload
        published = p.get("published")
        outlet = str(p.get("outlet") or "")
        items.append(
            FeedItem(
                title=str(p.get("title") or ""),
                link=str(p.get("link") or ""),
                outlet=outlet,
                published_at=datetime.fromisoformat(published) if published else r.observed_at,
                local=outlet in LOCAL_OUTLETS,
            )
        )
    return [i for i in items if i.title]


def edition_payload(edition: Edition, local_date: date) -> dict[str, Any]:
    return {
        "date": local_date.isoformat(),
        "title": "Slow Saturday" if edition.weekend else "The Edition",
        "weekend": edition.weekend,
        "closing": edition.closing,
        "stories": [
            {
                "headline": s.headline,
                "outlets": list(s.outlets),
                "local": s.local,
                "first_seen": s.first_seen.isoformat(),
                "last_seen": s.last_seen.isoformat(),
                "items": [
                    {
                        "title": i.title,
                        "link": i.link,
                        "outlet": i.outlet,
                        "published_at": i.published_at.isoformat(),
                    }
                    for i in s.items
                ],
            }
            for s in edition.stories
        ],
    }


def build_snapshot(repo: Repository, settings: Settings, clock: Clock) -> bool:
    """Store today's edition unless one exists; True when a new snapshot was written."""
    now = clock.now()
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    edition = build_edition(_feed_items(repo, now), now, weekend=today.weekday() == SATURDAY)
    written = repo.session.execute(
        insert(EditionSnapshotRow)
        .values(local_date=today, built_at=now, payload=edition_payload(edition, today))
        .on_conflict_do_nothing(index_elements=["local_date"])
        .returning(EditionSnapshotRow.local_date)
    ).scalar_one_or_none()
    return written is not None


def todays_edition(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    """Today's frozen edition with `available: true`, or a clear empty state."""
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    row = repo.session.get(EditionSnapshotRow, today)
    if row is None:
        return {
            "available": False,
            "message": "Today's edition has not been built yet; it is built at 06:30 local time.",
        }
    return {"available": True, "built_at": row.built_at.isoformat(), **row.payload}


def make_edition_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            build_snapshot(repo, settings, clock)
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("edition build failed")

    return job
