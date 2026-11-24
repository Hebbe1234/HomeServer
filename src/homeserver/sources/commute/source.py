from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import httpx

from homeserver.core.clock import Clock, SystemClock
from homeserver.sources.base import Record
from homeserver.sources.commute.client import TIMEOUT_SECONDS, DriveTime, fetch_drive_time

HOME_TO_WORK = "home_to_work"
WORK_TO_HOME = "work_to_home"
# Weekday windows in local time, start inclusive, end exclusive.
WINDOWS: tuple[tuple[time, time, str], ...] = (
    (time(6, 30), time(8, 30), HOME_TO_WORK),
    (time(15, 0), time(17, 30), WORK_TO_HOME),
)

DriveTimeFetcher = Callable[[str, str, str], Awaitable[DriveTime]]


def commute_direction(now: datetime, tz: ZoneInfo) -> str | None:
    """The commute direction to poll at `now`, or None outside the windows and on weekends."""
    local = now.astimezone(tz)
    if local.weekday() >= 5:
        return None
    for start, end, direction in WINDOWS:
        if start <= local.time() < end:
            return direction
    return None


async def _fetch_with_client(api_key: str, origin: str, destination: str) -> DriveTime:
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        return await fetch_drive_time(client, api_key, origin, destination)


class CommuteSource:
    name = "commute"

    def __init__(
        self,
        api_key: str,
        home: str,
        work: str,
        tz: ZoneInfo,
        interval_minutes: int,
        max_age_minutes: int,
        clock: Clock | None = None,
        fetch_drive_time: DriveTimeFetcher = _fetch_with_client,
    ) -> None:
        self._api_key = api_key
        self._home = home
        self._work = work
        self._tz = tz
        self._clock = clock or SystemClock()
        self._fetch_drive_time = fetch_drive_time
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        now = self._clock.now().astimezone(UTC)
        direction = commute_direction(now, self._tz)
        if direction is None:
            return []
        origin, destination = (
            (self._home, self._work) if direction == HOME_TO_WORK else (self._work, self._home)
        )
        drive = await self._fetch_drive_time(self._api_key, origin, destination)
        return [
            Record(
                source=self.name,
                kind="drive_time",
                external_id=now.isoformat(),
                payload={
                    "direction": direction,
                    "travel_seconds": drive.travel_seconds,
                    "no_traffic_seconds": drive.no_traffic_seconds,
                    "delay_seconds": drive.delay_seconds,
                },
                observed_at=now,
            )
        ]
