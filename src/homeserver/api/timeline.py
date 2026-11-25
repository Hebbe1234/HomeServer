from datetime import date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository
from homeserver.timeline import ADAPTERS, TimelinePage, get_timeline_page

router = APIRouter()

DEFAULT_DAYS = 7
MAX_DAYS = 92
MAX_LIMIT = 500

GUIDANCE = (
    "Events are oldest first, with local times. If `truncated` is true the range held more "
    "events than were returned: ask again with a narrower from/to range or fewer `sources` "
    "instead of guessing what is missing. `sources_missing` lists requested sources that had "
    "no events in the range or could not be read; say so rather than assuming nothing happened."
)


class TimelineEventOut(BaseModel):
    time: datetime
    source: str
    kind: str
    title: str
    summary: str


class TimelineOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(serialization_alias="from")
    to: date
    events: list[TimelineEventOut]
    truncated: bool
    sources_missing: list[str]

    @classmethod
    def from_page(cls, start: date, end: date, page: TimelinePage) -> "TimelineOut":
        return cls(
            from_=start,
            to=end,
            events=[TimelineEventOut(**vars(e)) for e in page.events],
            truncated=page.truncated,
            sources_missing=page.sources_missing,
        )


def build_timeline(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    start: date | None,
    end: date | None,
    sources: str | list[str] | None,
    limit: int = 200,
) -> TimelineOut:
    """Raises ValueError for a bad range or an unknown source; the limit is clamped."""
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    end = end or today
    start = start or end - timedelta(days=DEFAULT_DAYS - 1)
    if start > end:
        raise ValueError("from must not be after to")
    if (end - start).days + 1 > MAX_DAYS:
        raise ValueError(f"the range may span at most {MAX_DAYS} days")
    names: list[str] | None = None
    if sources:
        names = (
            [s.strip() for s in sources.split(",") if s.strip()]
            if isinstance(sources, str)
            else list(sources)
        )
        unknown = [s for s in names if s not in ADAPTERS]
        if unknown:
            raise ValueError(f"unknown source {', '.join(unknown)}; valid: {', '.join(ADAPTERS)}")
    limit = max(1, min(limit, MAX_LIMIT))
    page = get_timeline_page(repo, settings, clock, start, end, names, limit)
    return TimelineOut.from_page(start, end, page)


@router.get("/timeline", response_model_by_alias=True)
def timeline(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    from_: Annotated[date | None, Query(alias="from", description="YYYY-MM-DD, local day")] = None,
    to: Annotated[date | None, Query(description="YYYY-MM-DD, local day")] = None,
    sources: Annotated[str | None, Query(description="comma separated source names")] = None,
    limit: int = 200,
) -> TimelineOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    try:
        return build_timeline(repo, settings, clock, from_, to, sources, limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
