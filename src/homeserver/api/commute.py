from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import CommuteResult, get_commute
from homeserver.slow_drives_job import DriveCause, drive_cause, get_commute_causes
from homeserver.store.repo import Repository

router = APIRouter()


class Sample(BaseModel):
    observed_at: datetime
    travel_seconds: int
    delay_seconds: int


class TypicalBucket(BaseModel):
    weekday: int  # 0 = Monday, home zone
    hour: int
    median_travel_seconds: float
    samples: int


class TypicalSlot(BaseModel):
    weekday: int  # 0 = Monday, home zone
    slot: int  # 30-minute slot of the day, 0 = 00:00-00:30 ... 47 = 23:30-24:00
    median_travel_seconds: float
    samples: int


class NextTypical(BaseModel):
    starts_at: datetime  # start of the next commute window of this direction
    median_travel_seconds: float
    worst_slot_start: str  # "HH:MM" home zone
    worst_slot_travel_seconds: float
    samples: int


class DirectionOut(BaseModel):
    direction: str  # home_to_work or work_to_home
    latest: Sample
    typical: list[TypicalBucket]
    worst: Sample
    typical_slots: list[TypicalSlot]
    typical_now: float | None  # median for the weekday-slot of the latest sample
    typical_now_samples: int
    delta_seconds: float | None  # latest minus typical_now
    age_minutes: int
    live: bool  # false when the latest sample is 20 minutes or older
    # learning (< 5 samples), normal, slower, much_slower, lighter; null when not live
    verdict: str | None
    next_typical: NextTypical | None
    # Short cause of a slow drive; "no known cause" when nothing matches, null when not slow.
    cause: str | None = None
    minutes_lost: float | None = None


class CauseOut(BaseModel):
    cause: str  # venue, or the cause kind (weather, day_kind, none) when there is no venue
    kind: str
    count: int
    avg_minutes_lost: float
    last_seen: datetime
    repeat: bool  # 3 or more slow drives


class Commute(BaseModel):
    directions: list[DirectionOut]
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(
        cls, result: CommuteResult, causes: dict[str, DriveCause] | None = None
    ) -> "Commute":
        causes = causes or {}
        return cls(
            directions=[
                DirectionOut(
                    direction=d.direction,
                    latest=Sample(**vars(d.latest)),
                    typical=[TypicalBucket(**vars(b)) for b in d.typical],
                    worst=Sample(**vars(d.worst)),
                    typical_slots=[TypicalSlot(**vars(b)) for b in d.typical_slots],
                    typical_now=d.typical_now,
                    typical_now_samples=d.typical_now_samples,
                    delta_seconds=d.delta_seconds,
                    age_minutes=d.age_minutes,
                    live=d.live,
                    verdict=d.verdict,
                    next_typical=(
                        NextTypical(**vars(d.next_typical)) if d.next_typical is not None else None
                    ),
                    cause=causes[d.direction].cause if d.direction in causes else None,
                    minutes_lost=(
                        causes[d.direction].minutes_lost if d.direction in causes else None
                    ),
                )
                for d in result.directions
            ],
            as_of=result.as_of,
            stale=result.stale,
        )


def commute_causes(
    repo: Repository, settings: Settings, result: CommuteResult
) -> dict[str, DriveCause]:
    """The cause of each direction's latest drive, for the directions where it is slow."""
    found = {}
    for d in result.directions:
        cause = drive_cause(
            repo, settings, d.direction, d.latest.observed_at, d.verdict, d.delta_seconds
        )
        if cause is not None:
            found[d.direction] = cause
    return found


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/commute")
def commute(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=90)] = 14,
) -> Commute:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_commute(repo, settings, clock, days)
    if result is None:
        raise HTTPException(status_code=404, detail="no commute data yet")
    return Commute.from_result(result, commute_causes(repo, settings, result))


@router.get("/commute/causes")
def commute_causes_route(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    weeks: Annotated[int, Query(ge=1, le=52)] = 8,
) -> list[CauseOut]:
    clock: Clock = request.app.state.clock
    return [CauseOut(**vars(c)) for c in get_commute_causes(repo, clock, weeks)]
