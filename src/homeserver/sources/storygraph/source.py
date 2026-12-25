from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Protocol

from homeserver.sources.base import Record
from homeserver.sources.storygraph.lists import ListedBook, StoryGraphAuthError
from homeserver.sources.storygraph.parser import KIND, SOURCE


class ListFetcher(Protocol):
    async def fetch(self) -> list[ListedBook]: ...


class StoryGraphSource:
    """Stores one `book` record per listed book (same shape as the CSV importer's records).

    Errors are re-raised with the cookie scrubbed and without the original traceback, so the
    secret cannot reach logs or `last_error`.
    """

    name = SOURCE

    def __init__(
        self,
        client: ListFetcher,
        secrets: Sequence[str],
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._secrets = [s for s in secrets if s]
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

    def _scrub(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text

    async def fetch(self) -> list[Record]:
        try:
            books = await self._client.fetch()
        except StoryGraphAuthError as exc:
            raise StoryGraphAuthError(self._scrub(str(exc))) from None
        except Exception as exc:
            raise RuntimeError(self._scrub(str(exc) or type(exc).__name__)) from None
        observed_at = self._now()
        # One book can be listed under several edition ids; keep the first per title+authors+list.
        seen: set[tuple[str, tuple[str, ...], str]] = set()
        unique: list[ListedBook] = []
        for b in books:
            key = (" ".join(b.title.casefold().split()), tuple(b.authors), b.status)
            if key not in seen:
                seen.add(key)
                unique.append(b)
        return [
            Record(
                source=self.name,
                kind=KIND,
                external_id=b.book_id,
                payload={
                    "title": b.title,
                    "authors": b.authors,
                    "read_status": b.status,
                    "rating": b.rating,
                    "last_date_read": b.finished.isoformat() if b.finished else None,
                },
                observed_at=observed_at,
            )
            for b in unique
        ]
