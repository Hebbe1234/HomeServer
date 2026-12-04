import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pencilled import PencilledBlock, get_pencilled
from homeserver.sources.base import Record
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/pencilled")


class PencilledOut(BaseModel):
    task_id: str
    title: str
    start: datetime
    end: datetime

    @classmethod
    def from_block(cls, b: PencilledBlock) -> "PencilledOut":
        return cls(task_id=b.task_id, title=b.title, start=b.start, end=b.end)


@router.get("")
def list_pencilled(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> list[PencilledOut]:
    """Tasks pencilled into the free gaps of the next two weeks (read-only suggestions)."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return [PencilledOut.from_block(b) for b in get_pencilled(repo, settings, clock)]


def make_weekly_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    """Weekly job: store how many blocks are pencilled (record pencilled/weekly, for Grafana)."""

    def run_once() -> None:
        now = clock.now()
        with open_repo() as repo:
            blocks = get_pencilled(repo, settings, clock)
            minutes = sum(int((b.end - b.start).total_seconds() // 60) for b in blocks)
            week = now.astimezone(ZoneInfo(settings.timezone)).date().isoformat()
            repo.upsert_record(
                Record(
                    "pencilled", "weekly", week, {"blocks": len(blocks), "minutes": minutes}, now
                )
            )
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("weekly pencilled job failed")

    return job
