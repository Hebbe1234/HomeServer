import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.instapaper.client import (
    ARCHIVE,
    HOME,
    Bookmark,
    Folder,
    InstapaperClient,
    InstapaperError,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "instapaper"
BASE = "https://www.instapaper.com/api/2/"
TOKEN = "s3cret-token-value"  # noqa: S105 - fake test value


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    return data


async def test_list_folders_parses_the_user_folders() -> None:
    with respx.mock:
        route = respx.get(BASE + "folders").respond(json=load("folders.json"))
        folders = await InstapaperClient(TOKEN).list_folders()

    assert folders == [
        Folder(101, "Folder One", "folder-one"),
        Folder(102, "Folder Two", "folder-two"),
    ]
    assert route.calls.last.request.headers["Authorization"] == f"Bearer {TOKEN}"


async def test_home_is_read_with_section_home_and_mapped() -> None:
    with respx.mock:
        route = respx.get(BASE + "bookmarks").respond(json=load("bookmarks_home.json"))
        bookmarks = await InstapaperClient(TOKEN).list_bookmarks(HOME)

    params = route.calls.last.request.url.params
    assert params["section"] == "home"
    assert "folder_id" not in params
    assert bookmarks[0] == Bookmark(
        id=1,
        url="https://example.test/a",
        title="Title A",
        progress=0.25,
        liked=True,
        archived=False,
        saved_at=datetime(2025, 8, 12, 12, 0, tzinfo=UTC),
        tags=["tag-x"],
        folder="unread",
    )
    assert (bookmarks[1].url, bookmarks[1].title, bookmarks[1].tags) == (None, None, [])


async def test_folder_is_read_by_numeric_id_and_archive_by_section() -> None:
    with respx.mock:
        route = respx.get(BASE + "bookmarks").mock(
            side_effect=lambda req: httpx.Response(
                200,
                json=load(
                    "bookmarks_folder_101.json"
                    if req.url.params.get("folder_id") == "101"
                    else "bookmarks_archive.json"
                ),
            )
        )
        client = InstapaperClient(TOKEN)
        in_folder = await client.list_bookmarks(Folder(101, "Folder One", "folder-one"))
        archived = await client.list_bookmarks(ARCHIVE)

    assert route.calls[0].request.url.params["folder_id"] == "101"
    assert "section" not in route.calls[0].request.url.params
    assert route.calls[1].request.url.params["section"] == "archive"
    assert [(b.id, b.folder) for b in in_folder] == [(3, "folder-one")]
    assert [(b.id, b.archived) for b in archived] == [(4, True)]


async def test_pagination_follows_offset_until_a_short_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("homeserver.sources.instapaper.client.PAGE_SIZE", 2)
    one = load("bookmarks_home.json")["bookmarks"]
    two = load("bookmarks_folder_101.json")["bookmarks"]
    with respx.mock:
        route = respx.get(BASE + "bookmarks").mock(
            side_effect=lambda req: httpx.Response(
                200, json={"bookmarks": one if req.url.params["offset"] == "0" else two, "total": 3}
            )
        )
        bookmarks = await InstapaperClient(TOKEN).list_bookmarks(HOME)

    assert [b.id for b in bookmarks] == [1, 2, 3]
    assert [c.request.url.params["offset"] for c in route.calls] == ["0", "2"]


@pytest.mark.parametrize(
    ("status", "text"),
    [(401, "401"), (429, "rate limit"), (500, "500")],
)
async def test_http_errors_raise_without_the_token(status: int, text: str) -> None:
    with respx.mock:
        respx.get(BASE + "folders").respond(status, json={"error": {"message": TOKEN}})
        with pytest.raises(InstapaperError) as info:
            await InstapaperClient(TOKEN).list_folders()

    assert text in str(info.value)
    assert TOKEN not in str(info.value)


async def test_network_error_raises_without_the_token() -> None:
    with respx.mock:
        respx.get(BASE + "folders").mock(side_effect=httpx.ConnectError(f"boom {TOKEN}"))
        with pytest.raises(InstapaperError) as info:
            await InstapaperClient(TOKEN).list_folders()

    assert "ConnectError" in str(info.value)
    assert TOKEN not in str(info.value)


async def test_malformed_bodies_raise() -> None:
    with respx.mock:
        respx.get(BASE + "folders").respond(text="not json")
        respx.get(BASE + "bookmarks").respond(json={"bookmarks": [{"title": "no id"}]})
        client = InstapaperClient(TOKEN)
        with pytest.raises(InstapaperError):
            await client.list_folders()
        with pytest.raises(InstapaperError):
            await client.list_bookmarks(HOME)
