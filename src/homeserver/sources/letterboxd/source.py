from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.base import Record
from homeserver.sources.letterboxd.client import TIMEOUT_SECONDS, FilmEntry, fetch_diary
from homeserver.sources.letterboxd.keys import watch_key

DiaryFetcher = Callable[[str], Awaitable[list[FilmEntry]]]


class LetterboxdSource:
    name = "letterboxd"

    def __init__(
        self,
        username: str,
        tz: ZoneInfo,
        interval_minutes: int,
        max_age_minutes: int,
        fetch_entries: DiaryFetcher | None = None,
    ) -> None:
        self._username = username
        self._tz = tz
        self._fetch_entries = fetch_entries or self._fetch_with_client
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def _fetch_with_client(self, username: str) -> list[FilmEntry]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            return await fetch_diary(client, username)

    async def fetch(self) -> list[Record]:
        entries = await self._fetch_entries(self._username)
        return [
            Record(
                source=self.name,
                kind="film_watch",
                external_id=watch_key(e.title, e.year, e.watched_date),
                payload={
                    "title": e.title,
                    "year": e.year,
                    "rating": e.rating,
                    "rewatch": e.rewatch,
                    "tmdb_id": e.tmdb_id,
                    "link": e.link,
                    "review_text": e.review_text,
                },
                observed_at=datetime.combine(
                    e.watched_date, time(12, 0), tzinfo=self._tz
                ).astimezone(UTC),
            )
            for e in entries
        ]
