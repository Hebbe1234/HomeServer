"""Local copy of the page behind an Instapaper bookmark: raw HTML plus readable text.

`archive_bookmark` fetches one URL politely (honest User-Agent, timeout, size cap, HTML only),
writes `<id>.html` and `<id>.txt` under the archive directory and returns the outcome. It never
raises: every failure becomes a result status. File names are built from the integer bookmark id
only, so a URL or title can never influence where a file lands.

Statuses: `saved`; `gone` (404/410); `blocked` (401/402/403/451 or a login/paywall page);
`failed` (anything else, retry later). `pending` is only used by callers before a first try.
"""

import asyncio
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from lxml import html as lxml_html
from readability import Document

log = logging.getLogger(__name__)

PENDING = "pending"
SAVED = "saved"
BLOCKED = "blocked"
FAILED = "failed"
GONE = "gone"

USER_AGENT = "HomeServer-archive/1.0 (personal read-it-later copy; one fetch per page)"
TIMEOUT_SECONDS = 20.0
MAX_BYTES = 5_000_000
MAX_REDIRECTS = 5
# A page whose readable text is shorter than this and contains a marker is a wall, not an article.
WALL_MAX_TEXT = 1500
WALL_MARKERS = (
    "subscribe to continue",
    "subscribe to read",
    "sign in to read",
    "log in to read",
    "log in to continue",
    "sign in to continue",
    "create a free account to continue",
    "subscribers only",
    "for subscribers",
    "abonnement",
    "log ind for at læse",
)


@dataclass(frozen=True)
class ArchiveResult:
    status: str
    path: str | None = None
    bytes: int | None = None
    fetched_at: datetime | None = None
    error: str | None = None


def new_client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=transport,
        timeout=TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
        follow_redirects=True,
        max_redirects=MAX_REDIRECTS,
    )


async def archive_bookmark(
    client: httpx.AsyncClient,
    bookmark_id: int,
    url: str,
    archive_dir: Path,
    max_bytes: int = MAX_BYTES,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> ArchiveResult:
    """Fetch `url` and store it as `<bookmark_id>.html` / `.txt` in `archive_dir`."""
    at = now()
    try:
        if type(bookmark_id) is not int or bookmark_id < 0:
            return ArchiveResult(FAILED, fetched_at=at, error="bad bookmark id")
        if not url.lower().startswith(("http://", "https://")):
            return ArchiveResult(FAILED, fetched_at=at, error="not an http(s) url")
        fetched = await _fetch(client, url, max_bytes)
        if isinstance(fetched, ArchiveResult):
            return ArchiveResult(fetched.status, fetched_at=at, error=fetched.error)
        text = await asyncio.to_thread(_readable_text, fetched)
        if len(text) < WALL_MAX_TEXT and any(m in text.lower() for m in WALL_MARKERS):
            return ArchiveResult(BLOCKED, fetched_at=at, error="login or paywall page")
        html_path = await asyncio.to_thread(_write, archive_dir, bookmark_id, fetched, text)
        return ArchiveResult(SAVED, str(html_path), len(fetched), at)
    except Exception as exc:
        log.warning("archive of bookmark %s failed: %s", bookmark_id, type(exc).__name__)
        return ArchiveResult(FAILED, fetched_at=at, error=f"{type(exc).__name__}: {exc}"[:300])


async def _fetch(client: httpx.AsyncClient, url: str, max_bytes: int) -> bytes | ArchiveResult:
    """The body, or an ArchiveResult (status and error only) when the page cannot be saved."""
    async with client.stream("GET", url) as response:
        code = response.status_code
        if code in (404, 410):
            return ArchiveResult(GONE, error=f"HTTP {code}")
        if code in (401, 402, 403, 451):
            return ArchiveResult(BLOCKED, error=f"HTTP {code}")
        if code >= 400 or code < 200:
            return ArchiveResult(FAILED, error=f"HTTP {code}")
        ctype = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype not in ("text/html", "application/xhtml+xml"):
            return ArchiveResult(FAILED, error=f"unsupported content-type {ctype or 'none'}")
        length = response.headers.get("content-length", "")
        if length.isdigit() and int(length) > max_bytes:
            return ArchiveResult(FAILED, error="page too large")
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > max_bytes:
                return ArchiveResult(FAILED, error="page too large")
        return bytes(body)


def _readable_text(body: bytes) -> str:
    summary = Document(body).summary(html_partial=True)
    return " ".join(str(lxml_html.fromstring(summary).text_content()).split())


def _write(archive_dir: Path, bookmark_id: int, body: bytes, text: str) -> Path:
    archive_dir.mkdir(parents=True, exist_ok=True)
    html_path = archive_dir / f"{bookmark_id}.html"
    _atomic(html_path, body)
    _atomic(archive_dir / f"{bookmark_id}.txt", text.encode())
    return html_path


def _atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
