"""POST /capture and GET /capture: things shared to the hub (a link or a note) to triage later.

Auth comes from the global middleware (POST needs the additive scope, GET the read scope).
"""

import datetime as dt
import re
from collections.abc import Iterator
from enum import StrEnum
from typing import Annotated
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from homeserver.api.ui_events import device_id
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.core.ratelimit import RateLimiter
from homeserver.search.indexer import reindex
from homeserver.sources.todoist.client import TIMEOUT_SECONDS, TodoistWriteError, create_task
from homeserver.store.models import CaptureRow
from homeserver.store.repo import Repository

router = APIRouter()

MAX_TEXT = 10_000
MAX_URL = 2_048
MAX_APP = 64
DUPLICATE_WINDOW = dt.timedelta(hours=24)
RATE_MAX = 30
RATE_WINDOW = dt.timedelta(minutes=1)


class CaptureStatus(StrEnum):
    NEW = "new"
    ARCHIVED = "archived"
    TASK = "task"
    DISMISSED = "dismissed"


class CaptureIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, max_length=MAX_TEXT)
    url: str | None = Field(default=None, max_length=MAX_URL)
    app: str | None = Field(default=None, max_length=MAX_APP)

    @field_validator("text", "url", "app")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        value = value.strip() if value is not None else None
        return value or None

    @field_validator("url")
    @classmethod
    def _http_only(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parts = urlsplit(value)
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            raise ValueError("url must be an http or https address")
        return value

    @model_validator(mode="after")
    def _not_empty(self) -> "CaptureIn":
        if self.text is None and self.url is None:
            raise ValueError("send text or url")
        return self


class CaptureOut(BaseModel):
    id: int
    kind: str
    text: str | None
    url: str | None
    app: str | None
    created_at: dt.datetime
    status: str
    archive_status: str | None = None
    archive_error: str | None = None


class CaptureListOut(BaseModel):
    items: list[CaptureOut]


def _out(row: CaptureRow) -> CaptureOut:
    return CaptureOut(
        id=row.id,
        kind=row.kind,
        text=row.text,
        url=row.url,
        app=row.app,
        created_at=row.created_at,
        status=row.status,
        archive_status=row.archive_status,
        archive_error=row.archive_error,
    )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.post("/capture", status_code=201)
def post_capture(
    body: CaptureIn,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    repo: Annotated[Repository, Depends(get_repo)],
) -> CaptureOut:
    clock: Clock = request.app.state.clock
    now = clock.now()
    key = device_id(request)
    limiter: RateLimiter = request.app.state.capture_limiter
    if not limiter.allow(key, now):
        raise HTTPException(
            status_code=429,
            detail="too many capture requests",
            headers={"Retry-After": str(limiter.retry_after(key, now))},
        )
    if body.url is not None:
        existing = repo.find_recent_capture_by_url(body.url, now - DUPLICATE_WINDOW)
        if existing is not None:
            response.status_code = 200
            return _out(existing)
    row = repo.add_capture(
        kind="link" if body.url is not None else "text",
        text=body.text,
        url=body.url,
        app=body.app,
        at=now,
    )
    reindex(repo, ["capture"], ZoneInfo(request.app.state.settings.timezone))
    repo.session.commit()
    if row.url is not None:
        background.add_task(request.app.state.capture_archiver, row.id, row.url)
    return _out(row)


@router.get("/capture")
def get_capture(
    repo: Annotated[Repository, Depends(get_repo)],
    status: CaptureStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> CaptureListOut:
    rows = repo.list_captures(status=status.value if status else None, limit=limit)
    return CaptureListOut(items=[_out(r) for r in rows])


LINK_RE = re.compile(r"https?://\S+")
SHARE_APP = "share"


def _is_http(value: str) -> bool:
    parts = urlsplit(value)
    return parts.scheme.lower() in ("http", "https") and bool(parts.netloc)


def share_to_capture(*, title: str, text: str, url: str) -> CaptureIn:
    """Map a Web Share Target form (title, text, url) to a capture.

    Android Chrome often puts the page address in `text` and the page name in `title`, so a link
    is taken from `url`, else from the first address found in `text`.
    """
    title, text, url = title.strip(), text.strip(), url.strip()
    link = url if _is_http(url) and len(url) <= MAX_URL else None
    if link is None:
        found = LINK_RE.search(text)
        if found is not None and len(found.group(0)) <= MAX_URL and _is_http(found.group(0)):
            link = found.group(0)
    if link is not None and text == link:
        note = title  # the text was only the address: the title is the note
    else:
        note = "\n".join(part for part in (title, text) if part)
    return CaptureIn(text=note[:MAX_TEXT] or None, url=link, app=SHARE_APP)


@router.post("/share", include_in_schema=False)
async def post_share(
    request: Request,
    response: Response,
    background: BackgroundTasks,
    repo: Annotated[Repository, Depends(get_repo)],
) -> RedirectResponse:
    """Target of the installed PWA's share sheet (Android): a plain form post, then back home.

    It cannot carry the CSRF header (the OS submits the form), so auth exempts exactly this path;
    the SameSite=Lax session cookie keeps other sites from posting here.
    """
    form = parse_qs((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)

    def field(name: str) -> str:
        return form.get(name, [""])[0]

    try:
        body = share_to_capture(title=field("title"), text=field("text"), url=field("url"))
    except ValueError:
        return RedirectResponse("/", status_code=303)  # nothing usable was shared
    await run_in_threadpool(post_capture, body, request, response, background, repo)
    return RedirectResponse("/", status_code=303)


def _new_item(repo: Repository, capture_id: int) -> CaptureRow:
    row = repo.get_capture(capture_id)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown capture")
    if row.status != CaptureStatus.NEW:
        raise HTTPException(status_code=409, detail=f"capture is already {row.status}")
    return row


def _set_status(repo: Repository, row: CaptureRow, status: CaptureStatus) -> CaptureOut:
    repo.set_capture_status(row.id, status.value)
    repo.session.commit()
    return _out(row)


@router.post("/capture/{capture_id}/dismiss")
def dismiss_capture(capture_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> CaptureOut:
    return _set_status(repo, _new_item(repo, capture_id), CaptureStatus.DISMISSED)


@router.post("/capture/{capture_id}/archive")
def archive_capture(capture_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> CaptureOut:
    return _set_status(repo, _new_item(repo, capture_id), CaptureStatus.ARCHIVED)


@router.post("/capture/{capture_id}/task")
async def capture_to_task(
    capture_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> CaptureOut:
    """Create a Todoist task from the item and mark it `task`; a Todoist failure changes nothing."""
    settings: Settings = request.app.state.settings
    row = _new_item(repo, capture_id)
    if settings.todoist_token is None:
        raise HTTPException(status_code=503, detail="todoist is not configured")
    content = (row.text or row.url or "").splitlines()[0][:500] if (row.text or row.url) else ""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            await create_task(client, settings.todoist_token.get_secret_value(), content, row.url)
    except TodoistWriteError:
        raise HTTPException(status_code=502, detail="todoist request failed") from None
    return _set_status(repo, row, CaptureStatus.TASK)
