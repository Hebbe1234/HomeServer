from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import httpx

from homeserver.sources.base import Record
from homeserver.sources.nature.client import (
    TIMEOUT_SECONDS,
    Occurrence,
    distance_km,
    fetch_danish_name,
    fetch_occurrences,
)

WINDOW_DAYS = 14


@dataclass
class _Tally:
    count: int = 0
    nearest_km: float = float("inf")


class NatureSource:
    """Birds logged near home (GBIF), counted per species and ISO week.

    The window starts on a Monday, so every week it touches is complete and a re-run writes the
    same record ids with the same counts. A failed fetch raises and leaves stored records alone.
    """

    name = "nature"

    def __init__(
        self,
        lat: float,
        lon: float,
        radius_km: float,
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._lat = lat
        self._lon = lon
        self._radius_km = radius_km
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now
        self._danish: dict[int, str | None] = {}  # species key -> name; looked up once

    async def fetch(self) -> list[Record]:
        today = self._now().astimezone(UTC).date()
        start = _monday(today - timedelta(days=WINDOW_DAYS))
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            found = await fetch_occurrences(
                client, self._lat, self._lon, self._radius_km, start, today
            )
            await self._lookup_names(client, found)
        return self._records(found)

    async def _lookup_names(self, client: httpx.AsyncClient, found: list[Occurrence]) -> None:
        for key in sorted({o.species_key for o in found if o.species_key is not None}):
            if key not in self._danish:
                self._danish[key] = await fetch_danish_name(client, key)

    def _records(self, found: list[Occurrence]) -> list[Record]:
        names = {
            o.species: self._danish[o.species_key]
            for o in found
            if o.species_key is not None and self._danish.get(o.species_key)
        }
        tallies: dict[tuple[str, date], _Tally] = {}
        for o in found:
            tally = tallies.setdefault((o.species, _monday(o.day)), _Tally())
            tally.count += 1
            tally.nearest_km = min(
                tally.nearest_km, distance_km(self._lat, self._lon, o.latitude, o.longitude)
            )
        records = []
        for (species, monday), tally in sorted(tallies.items(), key=lambda kv: kv[0]):
            iso = monday.isocalendar()
            week = f"{iso.year}-W{iso.week:02d}"
            records.append(
                Record(
                    source=self.name,
                    kind="species_week",
                    external_id=f"{species}-{week}",
                    payload={
                        **({"name_da": names[species]} if species in names else {}),
                        "species": species,
                        "week": week,
                        "count": tally.count,
                        "nearest_km": round(tally.nearest_km, 2),
                    },
                    observed_at=datetime(monday.year, monday.month, monday.day, tzinfo=UTC),
                )
            )
        return records


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())
