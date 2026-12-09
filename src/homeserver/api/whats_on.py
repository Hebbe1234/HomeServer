from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from homeserver.calendar_feed import build_event_ics
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import WhatsOnResult, get_whats_on
from homeserver.sources.whats_on.event import EVENT_KINDS
from homeserver.store.repo import Repository

router = APIRouter()


class WhatsOnEventOut(BaseModel):
    kind: str
    title: str
    venue: str
    start: datetime
    end: datetime | None
    url: str | None
    provider: str
    language: str | None
    three_d: bool | None
    price: float | None
    free: bool
    seen: bool


class WhatsOn(BaseModel):
    events: list[WhatsOnEventOut]
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: WhatsOnResult) -> "WhatsOn":
        return cls(
            events=[WhatsOnEventOut(**vars(e)) for e in result.events],
            as_of=result.as_of,
            stale=result.stale,
        )


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


def check_kind(kind: str | None) -> None:
    if kind is not None and kind not in EVENT_KINDS:
        raise ValueError(f"kind must be one of: {', '.join(EVENT_KINDS)}")


@router.get("/whats-on")
def whats_on(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    day: Annotated[date | None, Query(alias="date")] = None,
    kind: str | None = None,
    venue: str | None = None,
    include_past: bool = False,
) -> WhatsOn:
    try:
        check_kind(kind)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_whats_on(repo, settings, clock, day, kind, venue, include_past)
    if result is None:
        raise HTTPException(status_code=404, detail="no events yet")
    return WhatsOn.from_result(result)


@router.get("/whats-on/{event_id}/event.ics")
def event_ics(
    event_id: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    """One What's-on event as an .ics file to add to a calendar app."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    record = next(
        (r for r in repo.list_records("whats_on", "event") if r.external_id == event_id), None
    )
    if record is None:
        raise HTTPException(status_code=404, detail="no such event")
    p = record.payload
    end = p.get("end")
    body = build_event_ics(
        clock.now(),
        ZoneInfo(settings.timezone),
        uid=f"whatson-{event_id}",
        summary=p["title"],
        start=datetime.fromisoformat(p["start"]),
        end=datetime.fromisoformat(end) if end else None,
        location=p.get("venue"),
        url=p.get("url"),
    )
    return Response(
        body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="event.ics"'},
    )
