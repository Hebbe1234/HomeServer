import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from homeserver.sources.base import Record
from homeserver.sources.squeeze.collector import PROC_DIR, collect_pressure

KIND = "pressure"


class SqueezeSource:
    name = "squeeze"

    def __init__(
        self,
        interval_minutes: int,
        max_age_minutes: int,
        proc_dir: Path = PROC_DIR,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._proc_dir = proc_dir
        self._now = now

    async def fetch(self) -> list[Record]:
        at = self._now()
        payload = await asyncio.to_thread(collect_pressure, proc_dir=self._proc_dir)
        return [
            Record(
                source=self.name,
                kind=KIND,
                external_id=at.isoformat(),
                payload=payload,
                observed_at=at,
            )
        ]
