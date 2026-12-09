from datetime import UTC, datetime, time

import httpx

from homeserver.sources.ark.client import TIMEOUT_SECONDS, fetch_books
from homeserver.sources.base import Record


class ArkSource:
    """One `book` record per Kiwix book: name, size, article count and zim date (no content).

    Keyed by book name with the zim date as `observed_at`, so a re-run rewrites the same rows and
    a new monthly zim adds a fresh observation of the same book. Not registered without ARK_URL.
    """

    name = "ark"

    def __init__(self, base_url: str, interval_minutes: int, max_age_minutes: int) -> None:
        self._base_url = base_url
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            books = await fetch_books(client, self._base_url)
        return [
            Record(
                source=self.name,
                kind="book",
                external_id=f"ark:{b.name}",
                payload={
                    "name": b.name,
                    "size_bytes": b.size_bytes,
                    "article_count": b.article_count,
                    "zim_date": b.zim_date.isoformat(),
                },
                observed_at=datetime.combine(b.zim_date, time(0), tzinfo=UTC),
            )
            for b in books
        ]
