"""Network source: one `device` record per MAC plus a `presence_change` record per transition,
and a `snapshot` (count of connected devices) per 15-minute slot for history.

The router lists only the clients connected right now, so a stored device that is absent from a
successful read is re-emitted with `online=false` (never deleted). Names and the known flag are the
hub's own (table `network_device_label`) and are never part of these records.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol

from homeserver.sources.base import Record
from homeserver.sources.network.client import RouterDevice
from homeserver.sources.network.vendors import vendor_for

SOURCE = "network"
KIND_DEVICE = "device"
KIND_CHANGE = "presence_change"
KIND_SNAPSHOT = "snapshot"
SNAPSHOT_MINUTES = 15


class RouterApi(Protocol):
    async def list_devices(self) -> list[RouterDevice]: ...


class NetworkSource:
    name = SOURCE

    def __init__(
        self,
        client: RouterApi,
        known: Callable[[], dict[str, dict[str, Any]]],
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`known` returns the stored device payloads by MAC."""
        self._client = client
        self._known = known
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

    async def fetch(self) -> list[Record]:
        previous = await asyncio.to_thread(self._known)
        devices = await self._client.list_devices()
        at = self._now()
        stamp = at.isoformat()
        records: list[Record] = []
        seen = set()
        for d in devices:
            seen.add(d.mac)
            old = previous.get(d.mac)
            payload = {
                "mac": d.mac,
                "ip": d.ip,
                "hostname": d.hostname,
                "dhcp": d.dhcp,
                "vendor": vendor_for(d.mac),
                "online": True,
                "first_seen": old["first_seen"] if old else stamp,
                "last_seen": stamp,
            }
            records.append(Record(SOURCE, KIND_DEVICE, d.mac, payload, at))
            if old is None or not old.get("online"):
                records.append(_change(d.mac, True, at))
        for mac, old in previous.items():
            if mac not in seen and old.get("online"):
                records.append(Record(SOURCE, KIND_DEVICE, mac, {**old, "online": False}, at))
                records.append(_change(mac, False, at))
        # Keyed by slot start, so polls within one slot overwrite each other: one row per 15 min.
        slot = at.replace(minute=at.minute - at.minute % SNAPSHOT_MINUTES, second=0, microsecond=0)
        records.append(Record(SOURCE, KIND_SNAPSHOT, slot.isoformat(), {"online": len(seen)}, at))
        return records


def _change(mac: str, online: bool, at: datetime) -> Record:
    return Record(
        SOURCE, KIND_CHANGE, f"{mac}@{at.isoformat()}", {"mac": mac, "online": online}, at
    )
