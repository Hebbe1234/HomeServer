"""Instapaper source: one `bookmark` record per bookmark, upserted by Instapaper's id.

Home, every folder the user has (read from the API each run, so a new or renamed folder needs no
code change) and Archive are read in full; a failure in any of them fails the run, so a bookmark
that is stored but missing from a complete read really is gone. It is re-emitted with `gone=true`
instead of being deleted, so the history stays. A bookmark that comes back is emitted again with
`gone=false`.
"""

import asyncio
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, Protocol

from homeserver.sources.base import Record
from homeserver.sources.instapaper.client import ARCHIVE, HOME, Bookmark, Folder

SOURCE = "instapaper"
KIND_BOOKMARK = "bookmark"


class InstapaperApi(Protocol):
    async def list_folders(self) -> list[Folder]: ...

    async def list_bookmarks(self, folder: Folder) -> list[Bookmark]: ...


class InstapaperSource:
    name = SOURCE

    def __init__(
        self,
        client: InstapaperApi,
        known: Callable[[], dict[str, dict[str, Any]]],
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`known` returns the payloads of the stored bookmarks not yet marked gone, by id."""
        self._client = client
        self._known = known
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

    async def fetch(self) -> list[Record]:
        previous = await asyncio.to_thread(self._known)
        folders = [HOME, *await self._client.list_folders(), ARCHIVE]
        seen: dict[str, Bookmark] = {}
        titles = {f.slug: f.title for f in folders}
        for folder in folders:
            for bookmark in await self._client.list_bookmarks(folder):
                seen.setdefault(str(bookmark.id), bookmark)
        observed_at = self._now()
        records = [
            Record(SOURCE, KIND_BOOKMARK, external_id, _payload(b, titles), observed_at)
            for external_id, b in seen.items()
        ]
        records.extend(
            Record(SOURCE, KIND_BOOKMARK, external_id, {**payload, "gone": True}, observed_at)
            for external_id, payload in previous.items()
            if external_id not in seen
        )
        return records


def _payload(bookmark: Bookmark, titles: dict[str, str]) -> dict[str, Any]:
    data = asdict(bookmark)
    data["saved_at"] = bookmark.saved_at.isoformat()
    data["folder_title"] = titles.get(bookmark.folder, bookmark.folder)
    data["gone"] = False
    return data
