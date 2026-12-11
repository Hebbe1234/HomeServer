"""Box pet day job: store the pet's final mood of the local day, once at the end of the day.

The row is upserted by local date, so running twice in a day keeps one row and a missed night
simply leaves a gap (which breaks the streak). A day without server metrics is stored as
unknown and is never healthy.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_box_pet
from homeserver.sources.base import Source
from homeserver.store.db import OpenRepo
from homeserver.store.models import BoxPetDayRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)


def store_box_pet_day(
    repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]
) -> None:
    """Upsert today's row (local date) from the current pet. Caller commits."""
    day = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    pet = get_box_pet(repo, settings, clock, sources)
    values = {"mood": pet.mood, "cause": pet.cause, "healthy": pet.mood == "happy"}
    repo.session.execute(
        insert(BoxPetDayRow)
        .values(day=day, **values)
        .on_conflict_do_update(index_elements=["day"], set_=values)
    )


def make_box_pet_job(
    settings: Settings,
    open_repo: OpenRepo,
    clock: Clock,
    sources: Callable[[], Sequence[Source]],
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            store_box_pet_day(repo, settings, clock, sources())
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("box pet day failed")

    return job
