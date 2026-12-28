"""Shipped log: the Sunday job, the stored weekly record and the read side.

The job turns the stored `merged_pr` records (written by the GitHub source) into a
`shipped_week` record keyed by ISO week (`2026-W49`), so re-running in the same week overwrites
it. An empty week stores an empty list. Only the finished sentences are kept, never PR titles
of skipped PRs and never PR bodies.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.shipped import WINDOW_DAYS, ShippedItem, build_shipped
from homeserver.sources.base import Record
from homeserver.sources.github.client import ShippedPr
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

SOURCE = "shipped"
KIND = "shipped_week"
DISMISS_KIND = "shipped_dismissed"
PLAIN_KIND = "shipped_plain"
RUN_HOUR = 8  # local hour of the Sunday job


@dataclass(frozen=True)
class ShippedWeek:
    week: str | None  # ISO week such as 2026-W49; None before the first run
    items: list[ShippedItem]
    generated_at: datetime | None


def week_key(day: date) -> str:
    iso = day.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _pr(record: Record) -> ShippedPr | None:
    p = record.payload
    try:
        return ShippedPr(
            number=int(p["number"]),
            title=str(p["title"]),
            merged_at=datetime.fromisoformat(str(p["merged_at"])),
            author=str(p.get("author", "")),
            labels=[str(x) for x in p.get("labels", [])],
        )
    except (KeyError, TypeError, ValueError):
        return None


def run_shipped(repo: Repository, clock: Clock, timezone: str) -> bool:
    """Store this ISO week's log when the local day is Sunday. Caller commits."""
    now = clock.now()
    today = now.astimezone(ZoneInfo(timezone)).date()
    if today.weekday() != 6:
        return False
    since = now - timedelta(days=WINDOW_DAYS + 1)
    prs = [p for r in repo.list_records("github", "merged_pr", since) if (p := _pr(r)) is not None]
    items = build_shipped(prs, now)
    repo.upsert_record(
        Record(
            SOURCE,
            KIND,
            week_key(today),
            {
                "week": week_key(today),
                "generated_at": now.isoformat(),
                "items": [{"area": i.area, "sentence": i.sentence, "link": i.link} for i in items],
            },
            now,
        )
    )
    return True


def load_shipped(repo: Repository, week: str | None) -> ShippedWeek:
    """The stored week (the latest when `week` is None); empty, not an error, when none exists."""
    records = repo.list_records(SOURCE, KIND)
    if week is not None:
        records = [r for r in records if r.external_id == week]
    if not records:
        return ShippedWeek(week, [], None)
    record = max(records, key=lambda r: r.external_id)
    payload = record.payload
    items = [
        ShippedItem(str(i["area"]), str(i["sentence"]), i.get("link"))
        for i in payload.get("items", [])
    ]
    return ShippedWeek(
        week=record.external_id,
        items=_with_plain(repo, record.external_id, items),
        generated_at=record.observed_at,
    )


def _plain_texts(repo: Repository, week: str) -> dict[str, str]:
    for r in repo.list_records(SOURCE, PLAIN_KIND):
        if r.external_id == week:
            return {str(k): str(v) for k, v in r.payload.get("texts", {}).items()}
    return {}


def _with_plain(repo: Repository, week: str, items: list[ShippedItem]) -> list[ShippedItem]:
    texts = _plain_texts(repo, week)
    return [replace(i, plain=texts.get(i.sentence)) for i in items]


def save_plain(repo: Repository, week: str, texts: dict[str, str], now: datetime) -> None:
    """Add plain-words texts (keyed by sentence) for `week`. Caller commits."""
    merged = {**_plain_texts(repo, week), **texts}
    repo.upsert_record(Record(SOURCE, PLAIN_KIND, week, {"texts": merged}, now))


def load_history(repo: Repository, now: datetime, timezone: str) -> list[ShippedWeek]:
    """Every finished week, newest first. A stored log wins; weeks from before the job existed
    (or that it missed) are rebuilt from the merged PRs, with the same Sunday cut-off."""
    stored = {
        r.external_id: load_shipped(repo, r.external_id) for r in repo.list_records(SOURCE, KIND)
    }
    prs = [p for r in repo.list_records("github", "merged_pr") if (p := _pr(r)) is not None]
    weeks = dict(stored)
    if prs:
        zone = ZoneInfo(timezone)
        day = min(p.merged_at for p in prs).astimezone(zone).date()
        sunday = day + timedelta(days=6 - day.weekday())
        while (cutoff := datetime.combine(sunday, time(RUN_HOUR), zone)) <= now:
            key = week_key(sunday)
            if key not in weeks:
                items = _with_plain(repo, key, build_shipped(prs, cutoff))
                weeks[key] = ShippedWeek(key, items, None)
            sunday += timedelta(days=7)
    return [weeks[key] for key in sorted(weeks, reverse=True)]


def make_shipped_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    """Runs daily at 08:00 local and acts only on Sundays."""

    def run_once() -> None:
        with open_repo() as repo:
            if run_shipped(repo, clock, settings.timezone):
                repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("shipped log failed")

    return job


def is_dismissed(repo: Repository, week: str) -> bool:
    return any(r.external_id == week for r in repo.list_records(SOURCE, DISMISS_KIND))


def dismiss_shipped(repo: Repository, week: str, now: datetime) -> None:
    """Remember that the card for `week` was dismissed. Idempotent. Caller commits."""
    repo.upsert_record(Record(SOURCE, DISMISS_KIND, week, {"week": week}, now))
