from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from homeserver.core.clock import Clock
from homeserver.queries import (
    NetworkDevice,
    NetworkSummary,
    list_network_devices,
    network_summary,
    update_network_device,
)
from homeserver.store.repo import Repository

router = APIRouter()


class NetworkDeviceOut(BaseModel):
    mac: str
    name: str | None
    known: bool
    ip: str
    hostname: str
    vendor: str | None
    online: bool
    first_seen: datetime
    last_seen: datetime

    @classmethod
    def from_device(cls, d: NetworkDevice) -> "NetworkDeviceOut":
        return cls(**vars(d))


class NetworkDevices(BaseModel):
    devices: list[NetworkDeviceOut]
    online: int
    unknown_online: int
    who_is_home: list[str]


class NetworkDevicePatch(BaseModel):
    name: Annotated[str | None, Field(max_length=100)] = None
    known: bool | None = None


class NetworkAggregates(BaseModel):
    """What the MCP tool shows: counts and friendly names only, never MACs, IPs or hostnames."""

    online: int
    unknown_online: int
    known_online_names: list[str]
    who_is_home: list[str]

    @classmethod
    def from_summary(cls, s: NetworkSummary) -> "NetworkAggregates":
        return cls(**vars(s))


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


@router.get("/network/devices")
def network_devices(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> NetworkDevices:
    clock: Clock = request.app.state.clock
    devices = list_network_devices(repo)
    summary = network_summary(devices, clock.now())
    return NetworkDevices(
        devices=[NetworkDeviceOut.from_device(d) for d in devices],
        online=summary.online,
        unknown_online=summary.unknown_online,
        who_is_home=summary.who_is_home,
    )


@router.patch("/network/devices/{mac}")
def patch_network_device(
    mac: str,
    patch: NetworkDevicePatch,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> NetworkDeviceOut:
    clock: Clock = request.app.state.clock
    device = update_network_device(
        repo, mac, clock.now(), patch.name, patch.known, "name" in patch.model_fields_set
    )
    if device is None:
        raise HTTPException(status_code=404, detail="unknown device")
    repo.session.commit()
    return NetworkDeviceOut.from_device(device)
