from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from homeserver.main import _instapaper_known_reader
from homeserver.sources.base import run_source
from homeserver.sources.instapaper.client import Bookmark, Folder
from homeserver.sources.instapaper.source import InstapaperSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


class _Ctx:
    def __init__(self, repo: Repository) -> None:
        self._repo = repo

    def __enter__(self) -> Repository:
        return self._repo

    def __exit__(self, *args: object) -> None:
        return None


class Client:
    def __init__(self, ids: list[int]) -> None:
        self.ids = ids

    async def list_folders(self) -> list[Folder]:
        return []

    async def list_bookmarks(self, folder: Folder) -> list[Bookmark]:
        if folder.slug != "unread":
            return []
        return [Bookmark(i, None, f"T{i}", 0.0, False, False, NOW, [], "unread") for i in self.ids]


async def test_vanished_bookmark_is_marked_gone_not_deleted(session: Session) -> None:
    repo = Repository(session)
    client = Client([1, 2])
    known = _instapaper_known_reader(lambda: _Ctx(repo))
    source = InstapaperSource(client, known, 120, 720, now=lambda: NOW)
    await run_source(source, repo, FixedClock(NOW))

    client.ids = [1]
    await run_source(source, repo, FixedClock(NOW + timedelta(hours=2)))
    stored = {r.external_id: r.payload["gone"] for r in repo.list_records("instapaper", "bookmark")}
    assert stored == {"1": False, "2": True}
    assert set(known()) == {"1"}  # a gone bookmark is not re-emitted every run

    client.ids = [1, 2]
    await run_source(source, repo, FixedClock(NOW + timedelta(hours=4)))
    stored = {r.external_id: r.payload["gone"] for r in repo.list_records("instapaper", "bookmark")}
    assert stored == {"1": False, "2": False}
