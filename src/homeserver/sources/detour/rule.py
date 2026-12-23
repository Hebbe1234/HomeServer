"""Detour price (#1553): TomTom waypoint client and the pure "almost free" rule."""

import math
from dataclasses import dataclass
from datetime import datetime

import httpx

from homeserver.sources.commute.client import fetch_route_summary

DETOUR_AFTER_HOUR = 15
GROUP_RADIUS_METRES = 150.0
_EARTH_RADIUS_METRES = 6_371_000.0


@dataclass(frozen=True)
class Detour:
    extra_seconds: int
    extra_metres: int


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float


async def fetch_detour(
    client: httpx.AsyncClient, api_key: str, origin: str, destination: str, waypoint: str
) -> Detour:
    """Extra drive time and distance of going origin -> waypoint -> destination versus direct.

    Both arguments are "lat,lon" strings. Raises CommuteFetchError (key-safe) on any failure.
    A waypoint that happens to be faster is clamped to zero.
    """
    direct_s, direct_m = await fetch_route_summary(client, api_key, [origin, destination])
    via_s, via_m = await fetch_route_summary(client, api_key, [origin, waypoint, destination])
    return Detour(extra_seconds=max(0, via_s - direct_s), extra_metres=max(0, via_m - direct_m))


def detour_rule(
    extra_seconds: int, is_work_day: bool, now: datetime, threshold_minutes: int
) -> bool:
    """Show a detour only on a commute work day, from 15:00 home time, when it is cheap enough."""
    return is_work_day and now.hour >= DETOUR_AFTER_HOUR and extra_seconds <= threshold_minutes * 60


def _distance_metres(a: Place, b: Place) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    d_lat = lat2 - lat1
    d_lon = math.radians(b.lon - a.lon)
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    return 2 * _EARTH_RADIUS_METRES * math.asin(math.sqrt(h))


def group_places(places: list[Place]) -> list[list[Place]]:
    """Group places within ~150 m of a group's first place into one stop (input order kept)."""
    groups: list[list[Place]] = []
    for place in places:
        for group in groups:
            if _distance_metres(group[0], place) <= GROUP_RADIUS_METRES:
                group.append(place)
                break
        else:
            groups.append([place])
    return groups
