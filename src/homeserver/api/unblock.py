from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from homeserver.api.admin import ACTOR, Client, Repo, _http_error
from homeserver.api.dev_activity import get_repo as get_read_repo
from homeserver.brief import SUNDAY, unblock_line
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pencil import Interval
from homeserver.pencilled import busy_intervals
from homeserver.sources.github.admin import (
    GithubAdminClient,
    GithubAdminError,
    GithubNotFound,
)
from homeserver.store.repo import Repository
from homeserver.unblock import (
    NEEDS_HUMAN_LABEL,
    UnblockItem,
    build_items,
    pick_gap,
    rank,
    tinker_gaps,
    total_line,
)

router = APIRouter()
AUDIT_ACTION = "unblock-done"


class UnblockItemOut(BaseModel):
    number: int
    title: str
    age_days: int
    minutes: int
    kind: str
    unlocks: list[str]

    @classmethod
    def from_item(cls, item: UnblockItem) -> "UnblockItemOut":
        return cls(**{**vars(item), "unlocks": list(item.unlocks)})


class TinkerBlockOut(BaseModel):
    start: datetime
    end: datetime
    numbers: list[int]


class UnblockOut(BaseModel):
    items: list[UnblockItemOut]
    total: str
    error: str | None = None
    tinker_block: TinkerBlockOut | None = None


def read_busy(repo: Repository, settings: Settings, clock: Clock) -> list[Interval]:
    """Calendar events as busy intervals; no calendar data means no suggestion, not a failure."""
    try:
        return busy_intervals(repo, settings, clock)
    except Exception:
        return []


async def load_unblock(
    settings: Settings, now: datetime, busy: list[Interval] | None = None
) -> UnblockOut:
    """The ranked owner items; a GitHub problem gives an empty list and an `error`, never a 500.

    With `busy` (calendar intervals) the best free slot for the top items is added as the
    read-only `tinker_block`.
    """
    if settings.github_token is None:
        return UnblockOut(items=[], total=total_line([]), error="GitHub is not configured")
    try:
        async with GithubAdminClient(
            settings.github_token.get_secret_value(), settings.github_repo
        ) as client:
            owner_items = await client.list_needs_human()
            all_open = await client.list_open_issues()
    except GithubAdminError as exc:
        return UnblockOut(items=[], total=total_line([]), error=str(exc))
    top = rank(build_items(owner_items, all_open, now), settings.unblock_limit)
    block = None
    if busy is not None and top:
        tz = ZoneInfo(settings.timezone)
        quiet = (settings.unblock_quiet_from_hour, settings.unblock_quiet_until_hour)
        found = pick_gap(top, tinker_gaps(busy, now, tz), tz, quiet)
        if found is not None:
            block = TinkerBlockOut(start=found.start, end=found.end, numbers=list(found.numbers))
    return UnblockOut(
        items=[UnblockItemOut.from_item(i) for i in top],
        total=total_line(top),
        error=None,
        tinker_block=block,
    )


async def sunday_unblock_line(settings: Settings, now: datetime) -> str | None:
    """The brief's Unblock desk line: only on Sundays (home time) and only when items exist."""
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    if today.weekday() != SUNDAY:
        return None  # no GitHub call on the other six days
    result = await load_unblock(settings, now)
    return unblock_line(result.total, len(result.items), today)


@router.get("/unblock")
async def unblock(
    request: Request, repo: Annotated[Repository, Depends(get_read_repo)]
) -> UnblockOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    busy = await run_in_threadpool(read_busy, repo, settings, clock)
    return await load_unblock(settings, clock.now(), busy)


class DoneOut(BaseModel):
    number: int
    state: str
    board_synced: bool
    audit_id: int


@router.post("/unblock/{number}/done")
async def unblock_done(
    number: int,
    request: Request,
    client: Client,
    repo: Repo,
) -> DoneOut:
    """One-tap Done: close an open `needs-human` issue as completed. Guarded by the admin token."""
    try:
        issue = await client.get_issue(number)
    except GithubNotFound:
        raise HTTPException(status_code=404, detail="No such issue") from None
    except GithubAdminError as exc:
        raise _http_error(exc) from None
    if issue.state != "open" or NEEDS_HUMAN_LABEL not in issue.labels:
        raise HTTPException(status_code=409, detail="Not an open needs-human issue")
    try:
        board = await client.close_issue(number)
    except GithubAdminError as exc:
        raise _http_error(exc) from None
    clock: Clock = request.app.state.clock
    try:
        entry = repo.add_audit(
            at=clock.now(),
            actor=ACTOR,
            action=AUDIT_ACTION,
            issue_number=number,
            previous_labels=issue.labels,
        )
        repo.session.commit()
    except BaseException:
        repo.session.rollback()
        raise
    return DoneOut(number=number, state="closed", board_synced=board, audit_id=entry.id)
