"""Once-a-day sync of the owner's Simkl series: lists, ratings and watched episodes.

Simkl's API rules ask for `/sync/activities` before any list request, so the lists are only
fetched when something changed.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol

from homeserver.sources.base import Record

if TYPE_CHECKING:
    from homeserver.store.repo import Repository

MIN_BETWEEN_CHECKS = timedelta(hours=24)
SERIES_KIND = "series"
EPISODE_KIND = "episode_watch"
MARKER_KIND = "sync"
TYPES = ("shows", "anime")

State = tuple[datetime | None, str | None]  # last check, activities stamp of the stored lists


class Client(Protocol):
    async def activities(self) -> str: ...

    async def all_items(self, kind: str) -> list[Any]: ...


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _records(item: dict[str, Any], kind: str, now: datetime) -> list[Record]:
    show = item["show"]
    ids = show["ids"]
    key = str(ids["simkl"])
    title = show["title"]
    series = Record(
        "simkl",
        SERIES_KIND,
        key,
        {
            "title": title,
            "year": show.get("year"),
            "type": kind,
            "status": item.get("status"),
            "rating": item.get("user_rating"),
            "rated_at": item.get("user_rated_at"),
            "watched_episodes": item.get("watched_episodes_count"),
            "total_episodes": item.get("total_episodes_count"),
            "added_at": item.get("added_to_watchlist_at"),
            "last_watched_at": item.get("last_watched_at"),
            "imdb_id": ids.get("imdb"),
            "tmdb_id": ids.get("tmdb"),
        },
        _time(item.get("added_to_watchlist_at")) or now,
    )
    episodes = [
        Record(
            "simkl",
            EPISODE_KIND,
            f"{key}:{season['number']}x{episode['number']}",
            {"title": title, "season": season["number"], "episode": episode["number"]},
            watched,
        )
        for season in item.get("seasons") or []
        for episode in season.get("episodes") or []
        if (watched := _time(episode.get("watched_at")))
    ]
    return [series, *episodes]


class SimklSource:
    name = "simkl"
    # Checks often, asks Simkl at most daily: a restart must not cause an extra request.
    interval_minutes = 360
    max_age_minutes = 2880

    def __init__(
        self,
        read_state: Callable[[], State],
        client: Client,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._read_state = read_state
        self._client = client
        self._now = now
        self._attempted: datetime | None = None
        self._error: str | None = None
        self.partial_error: str | None = None
        self.full = False  # whether the last run returned the whole lists

    async def fetch(self) -> list[Record]:
        now = self._now()
        self.full = False
        checked, stored = await asyncio.to_thread(self._read_state)
        recent = [t for t in (checked, self._attempted) if t and now - t < MIN_BETWEEN_CHECKS]
        if recent:
            self.partial_error = self._error  # a skipped run must not hide a failed fetch
            return []
        self._attempted = now
        self.partial_error = None
        try:
            stamp = await self._client.activities()
            records: list[Record] = []
            if stamp != stored:
                for kind in TYPES:
                    for item in await self._client.all_items(kind):
                        records += _records(item, kind, now)
                self.full = True
        except Exception as exc:
            self._error = str(exc)
            raise
        self._error = None
        return [*records, Record("simkl", MARKER_KIND, "last", {"activities": stamp}, now)]

    def prune(self, repo: "Repository", records: list[Record]) -> None:
        """Drop what left the lists; only a run that returned the whole lists may delete."""
        if self.full:
            for kind in (SERIES_KIND, EPISODE_KIND):
                keep = {r.external_id for r in records if r.kind == kind}
                repo.delete_records_except("simkl", kind, keep)
