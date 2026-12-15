from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from pydantic import BaseModel

from homeserver.brief import SUNDAY, unblock_line
from homeserver.core.config import Settings
from homeserver.sources.github.admin import GithubAdminClient, GithubAdminError
from homeserver.unblock import UnblockItem, build_items, rank, total_line

router = APIRouter()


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


class UnblockOut(BaseModel):
    items: list[UnblockItemOut]
    total: str
    error: str | None = None


async def load_unblock(settings: Settings, now: datetime) -> UnblockOut:
    """The ranked owner items; a GitHub problem gives an empty list and an `error`, never a 500."""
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
    return UnblockOut(
        items=[UnblockItemOut.from_item(i) for i in top], total=total_line(top), error=None
    )


async def sunday_unblock_line(settings: Settings, now: datetime) -> str | None:
    """The brief's Unblock desk line: only on Sundays (home time) and only when items exist."""
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    if today.weekday() != SUNDAY:
        return None  # no GitHub call on the other six days
    result = await load_unblock(settings, now)
    return unblock_line(result.total, len(result.items), today)


@router.get("/unblock")
async def unblock(request: Request) -> UnblockOut:
    return await load_unblock(request.app.state.settings, request.app.state.clock.now())
