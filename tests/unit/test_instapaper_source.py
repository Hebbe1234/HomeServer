from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import SecretStr

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.instapaper.client import (
    Bookmark,
    Folder,
    InstapaperError,
)
from homeserver.sources.instapaper.source import InstapaperSource

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
SAVED = datetime(2026, 11, 1, tzinfo=UTC)


def bm(id: int, folder: str) -> Bookmark:
    return Bookmark(
        id, f"https://example.test/{id}", f"T{id}", 0.5, False, False, SAVED, [], folder
    )


class FakeClient:
    def __init__(self, folders: list[Folder], lists: dict[str, list[Bookmark]]) -> None:
        self.folders = folders
        self.lists = lists
        self.fail: Exception | None = None

    async def list_folders(self) -> list[Folder]:
        if self.fail:
            raise self.fail
        return self.folders

    async def list_bookmarks(self, folder: Folder) -> list[Bookmark]:
        return self.lists.get(folder.slug, [])


async def test_records_carry_their_folder_and_new_folders_are_picked_up() -> None:
    client = FakeClient(
        [Folder(7, "Brand New", "brand-new")],
        {
            "unread": [bm(1, "unread")],
            "brand-new": [bm(2, "brand-new")],
            "archive": [bm(3, "archive")],
        },
    )
    source = InstapaperSource(client, lambda: {}, 120, 720, now=lambda: NOW)

    records = await source.fetch()

    assert [(r.source, r.kind, r.external_id) for r in records] == [
        ("instapaper", "bookmark", "1"),
        ("instapaper", "bookmark", "2"),
        ("instapaper", "bookmark", "3"),
    ]
    assert [(r.payload["folder"], r.payload["folder_title"]) for r in records] == [
        ("unread", "Home"),
        ("brand-new", "Brand New"),
        ("archive", "Archive"),
    ]
    first = records[0].payload
    assert first["gone"] is False
    assert first["saved_at"] == SAVED.isoformat()
    assert first["progress"] == 0.5
    assert records[0].observed_at == NOW


async def test_a_bookmark_in_two_lists_is_emitted_once() -> None:
    client = FakeClient([], {"unread": [bm(1, "unread")], "archive": [bm(1, "archive")]})
    records = await InstapaperSource(client, lambda: {}, 120, 720, now=lambda: NOW).fetch()
    assert [r.external_id for r in records] == ["1"]


async def test_a_vanished_bookmark_is_emitted_again_as_gone() -> None:
    old: dict[str, Any] = {"id": 9, "title": "T9", "folder": "unread", "gone": False}
    client = FakeClient([], {"unread": [bm(1, "unread")]})
    source = InstapaperSource(client, lambda: {"1": {"id": 1}, "9": old}, 120, 720, now=lambda: NOW)

    records = await source.fetch()

    by_id = {r.external_id: r.payload for r in records}
    assert by_id["9"] == {**old, "gone": True}
    assert by_id["1"]["gone"] is False


async def test_errors_propagate_so_last_error_is_recorded() -> None:
    client = FakeClient([], {})
    client.fail = InstapaperError("instapaper rejected the access token (HTTP 401)")
    source = InstapaperSource(client, lambda: {"9": {}}, 120, 720, now=lambda: NOW)
    with pytest.raises(InstapaperError):
        await source.fetch()


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def test_not_registered_without_a_token() -> None:
    assert "instapaper" not in [s.name for s in default_registry(_settings()).all()]
    blank = _settings(instapaper_access_token="")
    assert blank.instapaper_access_token is None


def test_registered_with_a_token_and_defaults() -> None:
    settings = _settings(instapaper_access_token=SecretStr("tok"))
    [source] = [s for s in default_registry(settings).all() if s.name == "instapaper"]
    assert (source.interval_minutes, source.max_age_minutes) == (120, 720)
