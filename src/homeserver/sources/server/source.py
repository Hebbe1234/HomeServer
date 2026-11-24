import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from homeserver.sources.base import Record
from homeserver.sources.server.collector import collect_metrics

KIND = "metrics"


class ServerHealthSource:
    name = "server"

    def __init__(
        self,
        disk_paths: Sequence[str],
        database_size: Callable[[], int | None],
        interval_minutes: int,
        max_age_minutes: int,
        backup_dir: str | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._disk_paths = list(disk_paths)
        self._database_size = database_size
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._backup_dir = backup_dir
        self._now = now

    async def fetch(self) -> list[Record]:
        at = self._now()
        # File and database reads are blocking: keep them off the event loop.
        payload = await asyncio.to_thread(
            collect_metrics,
            self._disk_paths,
            self._database_size,
            backup_dir=self._backup_dir,
            now=at,
        )
        return [
            Record(
                source=self.name,
                kind=KIND,
                external_id=at.isoformat(),
                payload=payload,
                observed_at=at,
            )
        ]
