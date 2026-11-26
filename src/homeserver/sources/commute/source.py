from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import httpx

from homeserver.core.clock import Clock, SystemClock
from homeserver.sources.base import Record
from homeserver.sources.commute.client import TIMEOUT_SECONDS, DriveTime, fetch_drive_time
from homeserver.sources.commute.windows import (
    DEFAULT_WINDOWS_SPEC,
    HOME_TO_WORK,
    WORK_TO_HOME,
    Window,
    parse_windows,
)

# Weekday windows in local time, start inclusive, end exclusive.
WINDOWS = parse_windows(DEFAULT_WINDOWS_SPEC)
NOON = time(12, 0)

DriveTimeFetcher = Callable[[str, str, str], Awaitable[DriveTime]]


def commute_direction(
    now: datetime, tz: ZoneInfo, windows: tuple[Window, ...] = WINDOWS
) -> str | None:
    """The commute direction to poll at `now`, or None outside the windows and on weekends."""
    local = now.astimezone(tz)
    if local.weekday() >= 5:
        return None
    for start, end, direction in windows:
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
        windows: tuple[Window, ...] = WINDOWS,
        idle_interval_minutes: int = 10,
    ) -> None:
        self._api_key = api_key
        self._home = home
        self._work = work
        self._tz = tz
        self._clock = clock or SystemClock()
        self._fetch_drive_time = fetch_drive_time
        self._windows = windows
        self._idle_interval_minutes = idle_interval_minutes
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        now = self._clock.now().astimezone(UTC)
        local = now.astimezone(self._tz)
        direction = commute_direction(now, self._tz, self._windows)
        in_window = direction is not None
        if direction is None:
            # Outside the rush windows: one fetch per idle interval. Runs are not aligned to the
            # clock, so take the first run that lands in each block rather than minute == 0.
            if local.minute % self._idle_interval_minutes >= self.interval_minutes:
                return []
            direction = HOME_TO_WORK if local.time() < NOON else WORK_TO_HOME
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
                    "in_window": in_window,
                },
                observed_at=now,
            )
        ]
