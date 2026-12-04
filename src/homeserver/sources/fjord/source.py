from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx

from homeserver.sources.base import Record
from homeserver.sources.fjord.client import (
    TIMEOUT_SECONDS,
    USER_AGENT,
    fetch_station,
)


class FjordSource:
    """DMI tide gauges: water level (sea_reg) and temperature (tw) per station.

    One request per station per poll. A record is keyed by (station, parameter, time), so repeated
    polls overlap harmlessly. A failed station raises and leaves the stored records untouched; a
    station with no recent value is simply skipped.
    """

    name = "fjord"

    def __init__(
        self,
        stations: dict[str, tuple[str, ...]],
        interval_minutes: int,
        max_age_minutes: int,
        value_max_age_minutes: int,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.stations = stations
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self.value_max_age = timedelta(minutes=value_max_age_minutes)
        self._clock = clock or (lambda: datetime.now(UTC))

    async def fetch(self) -> list[Record]:
        now = self._clock()
        records: list[Record] = []
        async with httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}
        ) as client:
            for station, parameters in self.stations.items():
                observations = await fetch_station(
                    client, station, parameters, now=now, max_age=self.value_max_age
                )
                records.extend(
                    Record(
                        source=self.name,
                        kind="observation",
                        external_id=f"{o.station}:{o.parameter}:{o.time.isoformat()}",
                        payload={"station": o.station, "parameter": o.parameter, "value": o.value},
                        observed_at=o.time,
                    )
                    for o in observations
                )
        return records
