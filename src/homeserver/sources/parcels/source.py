"""Poll the parcels still on their way every 2 hours and keep their status current.

The parcel table is the state; a run produces no observation records. A failure for one
parcel leaves its previous status, does not stop the others, and fails the run at the end.
"""

import asyncio
from datetime import timedelta
from typing import Protocol

from homeserver.core.clock import Clock
from homeserver.parcels import parcel_status
from homeserver.sources.base import Record
from homeserver.sources.parcels.client import ParcelsFetchError, TrackInfo
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Parcel

ARCHIVE_AFTER = timedelta(days=7)


class Client(Protocol):
    async def register(self, number: str, carrier: str | None) -> str | None: ...

    async def track(self, number: str, carrier: str | None) -> TrackInfo: ...


class ParcelsSource:
    name = "parcels"
    interval_minutes = 120
    max_age_minutes = 360
    replayable = False  # the aggregator only knows the status as it is now

    def __init__(self, open_repo: OpenRepo, client: Client, clock: Clock) -> None:
        self._open_repo = open_repo
        self._client = client
        self._clock = clock

    def _load(self) -> list[Parcel]:
        with self._open_repo() as repo:
            repo.archive_delivered_parcels(self._clock.now() - ARCHIVE_AFTER)
            repo.session.commit()
            return repo.list_parcels_to_poll()

    def _save(self, parcel: Parcel, carrier: str | None, info: TrackInfo | None) -> None:
        with self._open_repo() as repo:
            if info is None:
                repo.record_parcel_poll(parcel.id, carrier=carrier)
            else:
                status = parcel_status(info.status)
                delivered = self._clock.now() if status == "delivered" else None
                repo.record_parcel_poll(
                    parcel.id,
                    carrier=info.carrier or carrier,
                    status=status,
                    status_text=info.status_text,
                    eta=info.eta,
                    last_event_at=info.last_event_at,
                    delivered_at=delivered,
                )
            repo.session.commit()

    async def fetch(self) -> list[Record]:
        failures: list[str] = []
        for parcel in await asyncio.to_thread(self._load):
            carrier = parcel.carrier
            try:
                if parcel.status == "unknown":
                    carrier = await self._client.register(parcel.tracking_number, carrier)
                    await asyncio.to_thread(self._save, parcel, carrier, None)
                info = await self._client.track(parcel.tracking_number, carrier)
            except ParcelsFetchError as exc:
                failures.append(str(exc))
                continue
            await asyncio.to_thread(self._save, parcel, carrier, info)
        if failures:
            raise ParcelsFetchError(f"{len(failures)} parcel(s) failed, first: {failures[0]}")
        return []
