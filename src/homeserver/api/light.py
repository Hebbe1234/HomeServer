import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.light import LightResult, Status, get_light, weekly_outdoor_minutes
from homeserver.sources.base import Record
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository
from homeserver.weekly_review import last_full_week_start

logger = logging.getLogger(__name__)
router = APIRouter()


class LightOut(BaseModel):
    """Today's best daylight slot. The slot fields are set only when `status` is `slot`."""

    status: Status
    daylight_hours: float | None = None
    text: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    cloud_pct: float | None = None
    free_minutes: int | None = None

    @classmethod
    def from_result(cls, r: LightResult) -> "LightOut":
        s = r.slot
        return cls(
            status=r.status,
            daylight_hours=None if r.daylight_hours is None else round(r.daylight_hours, 2),
            text=r.text,
            starts_at=s.starts_at if s else None,
            ends_at=s.ends_at if s else None,
            cloud_pct=s.cloud_pct if s else None,
            free_minutes=s.free_minutes if s else None,
        )


def build_light(repo: Repository, settings: Settings, clock: Clock) -> LightOut:
    return LightOut.from_result(get_light(repo, settings, clock))


@router.get("/light")
def light(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> LightOut:
    """The best free daylight slot today (least cloud, then longest) on a short winter day."""
    return build_light(repo, request.app.state.settings, request.app.state.clock)


def make_weekly_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    """Weekly job: store last week's estimated outdoor daylight minutes (record light/weekly)."""

    def run_once() -> None:
        now = clock.now()
        tz = ZoneInfo(settings.timezone)
        week = last_full_week_start(now.astimezone(tz).date())
        with open_repo() as repo:
            minutes = weekly_outdoor_minutes(repo, settings, week, now)
            if minutes is None:
                return
            at = datetime.combine(week, time.min, tzinfo=tz).astimezone(UTC)
            repo.upsert_record(
                Record(
                    "light", "weekly", week.isoformat(), {"outdoor_daylight_minutes": minutes}, at
                )
            )
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("weekly light job failed")

    return job
