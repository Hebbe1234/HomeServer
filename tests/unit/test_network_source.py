from datetime import UTC, datetime
from typing import Any

import pytest

from homeserver.sources.network.client import RouterDevice
from homeserver.sources.network.source import NetworkSource
from homeserver.sources.network.vendors import PRIVATE, vendor_for

T1 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
T2 = datetime(2026, 11, 25, 12, 5, tzinfo=UTC)
PHONE = RouterDevice("02:00:00:00:00:02", "192.0.2.21", "example-phone", True)
PI = RouterDevice("b8:27:eb:00:00:01", "192.0.2.30", "example-pi", True)


class FakeRouter:
    def __init__(self, devices: list[RouterDevice]) -> None:
        self.devices = devices
        self.fail = False

    async def list_devices(self) -> list[RouterDevice]:
        if self.fail:
            raise RuntimeError("router down")
        return self.devices


def test_vendor_lookup() -> None:
    assert vendor_for("B8:27:EB:12:34:56") == "Raspberry Pi"
    assert vendor_for("02:00:00:00:00:02") == PRIVATE
    assert vendor_for("00:11:22:33:44:55") is None


async def test_new_devices_get_a_device_and_a_change_record() -> None:
    source = NetworkSource(FakeRouter([PI, PHONE]), dict, 5, 30, now=lambda: T1)
    records = await source.fetch()

    devices = {r.external_id: r.payload for r in records if r.kind == "device"}
    assert devices[PI.mac]["online"] is True
    assert devices[PI.mac]["vendor"] == "Raspberry Pi"
    assert devices[PI.mac]["first_seen"] == T1.isoformat() == devices[PI.mac]["last_seen"]
    changes = [r for r in records if r.kind == "presence_change"]
    assert {r.payload["mac"] for r in changes} == {PI.mac, PHONE.mac}
    assert all(r.payload["online"] is True for r in changes)
    assert not any("known" in p or "name" in p for p in devices.values())


async def test_unchanged_device_keeps_first_seen_and_adds_no_change() -> None:
    first = await NetworkSource(FakeRouter([PI]), dict, 5, 30, now=lambda: T1).fetch()
    known = {r.external_id: r.payload for r in first if r.kind == "device"}

    records = await NetworkSource(FakeRouter([PI]), lambda: known, 5, 30, now=lambda: T2).fetch()

    assert [r.kind for r in records] == ["device", "snapshot"]
    assert records[0].payload["first_seen"] == T1.isoformat()
    assert records[0].payload["last_seen"] == T2.isoformat()


async def test_vanished_device_goes_offline_once_with_a_history_row() -> None:
    known: dict[str, dict[str, Any]] = {
        PHONE.mac: {"mac": PHONE.mac, "online": True, "first_seen": "x", "last_seen": "y"}
    }
    records = await NetworkSource(FakeRouter([]), lambda: known, 5, 30, now=lambda: T2).fetch()

    device = next(r for r in records if r.kind == "device")
    assert device.payload["online"] is False and device.payload["last_seen"] == "y"
    change = next(r for r in records if r.kind == "presence_change")
    assert change.payload == {"mac": PHONE.mac, "online": False}

    known[PHONE.mac] = device.payload
    again = await NetworkSource(FakeRouter([]), lambda: known, 5, 30, now=lambda: T2).fetch()
    assert [r.kind for r in again] == ["snapshot"]  # no second offline row, just the count


async def test_returning_device_is_online_again_with_a_change_row() -> None:
    known = {PHONE.mac: {"mac": PHONE.mac, "online": False, "first_seen": "f", "last_seen": "l"}}
    records = await NetworkSource(FakeRouter([PHONE]), lambda: known, 5, 30, now=lambda: T2).fetch()
    assert next(r for r in records if r.kind == "device").payload["first_seen"] == "f"
    assert [r.payload["online"] for r in records if r.kind == "presence_change"] == [True]


async def test_a_failing_router_stores_nothing() -> None:
    router = FakeRouter([PHONE])
    router.fail = True
    with pytest.raises(RuntimeError):
        await NetworkSource(router, dict, 5, 30, now=lambda: T1).fetch()


async def test_every_fetch_adds_a_snapshot_keyed_by_its_15_minute_slot() -> None:
    late = datetime(2026, 11, 25, 12, 14, tzinfo=UTC)
    first = await NetworkSource(FakeRouter([PI, PHONE]), dict, 5, 30, now=lambda: T1).fetch()
    second = await NetworkSource(FakeRouter([PI]), dict, 5, 30, now=lambda: late).fetch()
    next_slot = datetime(2026, 11, 25, 12, 15, tzinfo=UTC)
    third = await NetworkSource(FakeRouter([PI]), dict, 5, 30, now=lambda: next_slot).fetch()

    snaps = [next(r for r in recs if r.kind == "snapshot") for recs in (first, second, third)]
    assert snaps[0].external_id == snaps[1].external_id == T1.isoformat()
    assert snaps[2].external_id == next_slot.isoformat()
    assert [s.payload for s in snaps] == [{"online": 2}, {"online": 1}, {"online": 1}]
    assert snaps[1].observed_at == late
