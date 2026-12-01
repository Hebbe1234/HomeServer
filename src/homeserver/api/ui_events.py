"""POST /ui-events: batches of UI interaction events, stored only as daily counts.

Only a card id (a slug), a kind from a fixed list and a timestamp are accepted; nothing else can
be stored. Auth comes from the global middleware (a write needs the additive scope).
"""

import asyncio
import datetime as dt
import hashlib
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator
from contextlib import AbstractContextManager
from enum import StrEnum
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from homeserver.core.auth import Principal, client_key
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.core.ratelimit import RateLimiter
from homeserver.store.repo import Repository

router = APIRouter()

MAX_BATCH = 50
KEEP_DAYS = 120
MAX_AGE = dt.timedelta(days=7)
MAX_AHEAD = dt.timedelta(days=1)
RATE_MAX_BATCHES = 30
RATE_WINDOW = dt.timedelta(minutes=1)


class UiEventKind(StrEnum):
    VIEW = "view"
    TAP = "tap"
    SWIPE = "swipe"
    OPEN = "open"
    CLOSE = "close"
    COMPLETE = "complete"


class UiEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    kind: UiEventKind
    at: AwareDatetime


class UiEventsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[UiEventIn] = Field(min_length=1, max_length=MAX_BATCH)


class UiEventsOut(BaseModel):
    accepted: int


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


def device_id(request: Request) -> str:
    """A stable, non-reversible id for the calling device (session, token or LAN address)."""
    principal = request.scope.get("homeserver_principal")
    if isinstance(principal, Principal) and principal.session_id:
        raw = f"session:{principal.session_id}"
    elif isinstance(principal, Principal) and principal.kind == "token":
        raw = f"token:{principal.name}"
    else:
        raw = f"addr:{client_key(request.scope)}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


@router.post("/ui-events", status_code=202)
def post_ui_events(
    body: UiEventsIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> UiEventsOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    now = clock.now()
    device = device_id(request)
    limiter: RateLimiter = request.app.state.ui_event_limiter
    if not limiter.allow(device, now):
        raise HTTPException(
            status_code=429,
            detail="too many ui-events requests",
            headers={"Retry-After": str(limiter.retry_after(device, now))},
        )
    tz = ZoneInfo(settings.timezone)
    counts: Counter[tuple[dt.date, str, str, str]] = Counter()
    for event in body.events:
        if not now - MAX_AGE <= event.at <= now + MAX_AHEAD:
            raise HTTPException(status_code=422, detail="event time is out of range")
        counts[(event.at.astimezone(tz).date(), event.card, event.kind.value, device)] += 1
    repo.add_ui_events(dict(counts))
    repo.session.commit()
    return UiEventsOut(accepted=len(body.events))


def make_cleanup(
    settings: Settings, open_repo: Callable[[], AbstractContextManager[Repository]], clock: Clock
) -> Callable[[], Awaitable[None]]:
    """Nightly job: delete roll-ups older than KEEP_DAYS."""
    tz = ZoneInfo(settings.timezone)

    def run() -> None:
        before = clock.now().astimezone(tz).date() - dt.timedelta(days=KEEP_DAYS)
        with open_repo() as repo:
            repo.prune_ui_events(before)
            repo.session.commit()

    async def nightly() -> None:
        await asyncio.to_thread(run)

    return nightly
