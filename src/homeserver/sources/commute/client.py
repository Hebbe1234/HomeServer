import logging
from dataclasses import dataclass

import httpx

# TomTom Routing API "Calculate Route". The API key is a query parameter, so error messages
# are built from the status code / exception type only, never from the URL.
TOMTOM_ROUTE_URL = "https://api.tomtom.com/routing/1/calculateRoute/{origin}:{destination}/json"
TIMEOUT_SECONDS = 10.0

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class CommuteFetchError(Exception):
    """TomTom could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class DriveTime:
    travel_seconds: int
    no_traffic_seconds: int
    delay_seconds: int


async def fetch_drive_time(
    client: httpx.AsyncClient, api_key: str, origin: str, destination: str
) -> DriveTime:
    """Current drive time from origin to destination ("lat,lon" strings) with live traffic."""
    url = TOMTOM_ROUTE_URL.format(origin=origin, destination=destination)
    return _parse(await _get_json(client, url, api_key))


async def fetch_route_summary(
    client: httpx.AsyncClient, api_key: str, points: list[str]
) -> tuple[int, int]:
    """(travel seconds with live traffic, length in metres) of a route through the "lat,lon"
    points in order (first = origin, last = destination, any in between are waypoints)."""
    url = TOMTOM_ROUTE_URL.format(origin=points[0], destination=":".join(points[1:]))
    body = await _get_json(client, url, api_key)
    summary = _route_summary(body)
    return _seconds(summary, "travelTimeInSeconds"), _seconds(summary, "lengthInMeters")


async def _get_json(client: httpx.AsyncClient, url: str, api_key: str) -> object:
    params = {
        "key": api_key,
        "traffic": "true",
        "departAt": "now",
        "computeTravelTimeFor": "all",
    }
    try:
        response = await client.get(url, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise CommuteFetchError(f"tomtom request failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise CommuteFetchError(f"tomtom request failed: {type(exc).__name__}") from None
    except ValueError as exc:
        raise CommuteFetchError("tomtom returned a non-JSON body") from exc
    return body


def _route_summary(body: object) -> dict[str, object]:
    routes = body.get("routes") if isinstance(body, dict) else None
    if not isinstance(routes, list) or not routes or not isinstance(routes[0], dict):
        raise CommuteFetchError("tomtom response has no routes")
    summary = routes[0].get("summary")
    if not isinstance(summary, dict):
        raise CommuteFetchError("tomtom route has no summary")
    return summary


def _parse(body: object) -> DriveTime:
    summary = _route_summary(body)
    return DriveTime(
        travel_seconds=_seconds(summary, "travelTimeInSeconds"),
        no_traffic_seconds=_seconds(summary, "noTrafficTravelTimeInSeconds"),
        delay_seconds=_seconds(summary, "trafficDelayInSeconds"),
    )


def _seconds(summary: dict[str, object], name: str) -> int:
    value = summary.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise CommuteFetchError(f"tomtom summary missing or malformed field: {name}")
    return round(value)
