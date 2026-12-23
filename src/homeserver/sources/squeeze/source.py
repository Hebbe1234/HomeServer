import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from homeserver.sources.base import Record
from homeserver.sources.squeeze.collector import PROC_DIR, collect_pressure
from homeserver.sources.squeeze.ledger import read_ledger

KIND = "pressure"
LEDGER_KIND = "docker_ledger"


class SqueezeSource:
    name = "squeeze"

    def __init__(
        self,
        interval_minutes: int,
        max_age_minutes: int,
        proc_dir: Path = PROC_DIR,
        squeeze_dir: Path | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._proc_dir = proc_dir
        self._squeeze_dir = squeeze_dir
        self._now = now

    async def fetch(self) -> list[Record]:
        at = self._now()
        payload = await asyncio.to_thread(collect_pressure, proc_dir=self._proc_dir)
        records = [
            Record(
                source=self.name,
                kind=KIND,
                external_id=at.isoformat(),
                payload=payload,
                observed_at=at,
            )
        ]
        # The daily Docker ledger: one record per sampled day, re-reads of the same file upsert.
        ledger = (
            await asyncio.to_thread(read_ledger, self._squeeze_dir) if self._squeeze_dir else None
        )
        if ledger is not None:
            sampled_at, numbers = ledger
            records.append(
                Record(
                    source=self.name,
                    kind=LEDGER_KIND,
                    external_id=sampled_at.date().isoformat(),
                    payload=numbers,
                    observed_at=sampled_at,
                )
            )
        return records
