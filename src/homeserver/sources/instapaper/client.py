"""Instapaper API v2 client (read-only).

Checked against the developer docs (https://www.instapaper.com/developers, API v2 reference):

- Auth is an OAuth 2 bearer token (`Authorization: Bearer ...`); a personal access token
  generated on the application's page never expires.
- `GET /api/2/folders` returns `{"folders": [{"id", "title", "slug", ...}]}`: only the folders
  the user created. Home, archive and liked are not folders.
- `GET /api/2/bookmarks` reads one list: `section=home` (default, bookmarks in no folder),
  `section=archive`, or `folder_id=<id>` for a folder (the numeric id, not the slug; the slug is
  not accepted). `limit` is 1-500 and `offset` pages through; `total` is the size of the list.
  The Home list is also known as "unread" in the app, so its folder slug here is `unread`.
- A bookmark's `progress.percentage` is a fraction 0.0-1.0, `time` is Unix seconds.
- Errors are reported with the HTTP status (401 bad token, 429 rate limited).

The API terms allow this use: a read-only personal sync that stores the user's own data, never
adds or alters bookmarks. The token is only ever sent in the Authorization header and never
appears in an exception message.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

BASE_URL = "https://www.instapaper.com/api/2/"
TIMEOUT_SECONDS = 20.0
PAGE_SIZE = 500
MAX_PAGES = 100  # safety net against an offset that never ends


class InstapaperError(Exception):
    """Instapaper could not be reached or returned an unusable response.

    The message never contains the token or a response body.
    """


@dataclass(frozen=True)
class Folder:
    """One list of bookmarks. `id` is None for the built-in Home and Archive lists."""

    id: int | None
    title: str
    slug: str


HOME = Folder(None, "Home", "unread")
ARCHIVE = Folder(None, "Archive", "archive")


@dataclass(frozen=True)
class Bookmark:
    id: int
    url: str | None
    title: str | None
    progress: float  # fraction read, 0.0-1.0
    liked: bool
    archived: bool
    saved_at: datetime  # when it was saved, UTC
    tags: list[str] = field(default_factory=list)
    folder: str = ""  # slug of the list it was read from


class InstapaperClient:
    def __init__(self, token: str, http: httpx.AsyncClient | None = None) -> None:
        self._headers = {"Authorization": f"Bearer {token}"}
        self._http = http

    async def list_folders(self) -> list[Folder]:
        """The folders the user created, in the user's order (Home and Archive not included)."""
        body = await self._get("folders", {})
        raw = body.get("folders")
        if not isinstance(raw, list):
            raise InstapaperError("instapaper response has no folder list")
        folders: list[Folder] = []
        for item in raw:
            if not isinstance(item, dict) or item.get("id") is None:
                raise InstapaperError("instapaper folder is malformed")
            try:
                folder_id = int(item["id"])
            except (TypeError, ValueError):
                raise InstapaperError("instapaper folder has a malformed id") from None
            title = str(item.get("title") or "")
            folders.append(Folder(folder_id, title, str(item.get("slug") or folder_id)))
        return folders

    async def list_bookmarks(self, folder: Folder) -> list[Bookmark]:
        """Every bookmark in one list, following pagination."""
        base: dict[str, Any] = {"limit": PAGE_SIZE}
        if folder.id is not None:
            base["folder_id"] = folder.id
        else:
            base["section"] = "archive" if folder.slug == ARCHIVE.slug else "home"
        bookmarks: list[Bookmark] = []
        for _ in range(MAX_PAGES):
            body = await self._get("bookmarks", {**base, "offset": len(bookmarks)})
            page = body.get("bookmarks")
            if not isinstance(page, list):
                raise InstapaperError("instapaper response has no bookmark list")
            bookmarks.extend(_parse_bookmark(item, folder) for item in page)
            total = body.get("total")
            if (
                not page
                or len(page) < PAGE_SIZE
                or (isinstance(total, int) and len(bookmarks) >= total)
            ):
                return bookmarks
        raise InstapaperError("instapaper pagination did not terminate")

    async def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            if self._http is not None:
                response = await self._http.get(
                    BASE_URL + path, params=params, headers=self._headers
                )
            else:
                async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as http:
                    response = await http.get(BASE_URL + path, params=params, headers=self._headers)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401:
                raise InstapaperError("instapaper rejected the access token (HTTP 401)") from None
            if status == 429:
                raise InstapaperError("instapaper rate limit hit (HTTP 429)") from None
            raise InstapaperError(f"instapaper request failed: HTTP {status}") from None
        except httpx.HTTPError as exc:
            # The chained exception text may echo request details, so it is not kept.
            raise InstapaperError(f"instapaper request failed: {type(exc).__name__}") from None
        except ValueError:
            raise InstapaperError("instapaper returned a non-JSON body") from None
        if not isinstance(body, dict):
            raise InstapaperError("instapaper returned an unexpected response")
        return body


def _parse_bookmark(item: object, folder: Folder) -> Bookmark:
    if not isinstance(item, dict):
        raise InstapaperError("instapaper bookmark is not an object")
    missing = [k for k in ("id", "time") if item.get(k) is None]
    if missing:
        raise InstapaperError(f"instapaper bookmark missing fields: {', '.join(missing)}")
    progress = item.get("progress")
    percentage = progress.get("percentage") if isinstance(progress, dict) else None
    tags = item.get("tags")
    try:
        return Bookmark(
            id=int(item["id"]),
            url=_text(item.get("url")),
            title=_text(item.get("title")),
            progress=float(percentage) if percentage is not None else 0.0,
            liked=bool(item.get("liked")),
            archived=bool(item.get("archived")),
            saved_at=datetime.fromtimestamp(int(item["time"]), UTC),
            tags=[t["name"] for t in tags if isinstance(t, dict) and isinstance(t.get("name"), str)]
            if isinstance(tags, list)
            else [],
            folder=folder.slug,
        )
    except (TypeError, ValueError, OverflowError, OSError) as exc:
        raise InstapaperError(f"instapaper bookmark has malformed fields: {exc}") from None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None
