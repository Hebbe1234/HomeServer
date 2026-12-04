import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

# DMI open data, oceanographic observations (no key; CC BY 4.0, see docs/fjord-pulse.md).
OBSERVATION_URL = "https://opendataapi.dmi.dk/v2/oceanObs/collections/observation/items"
USER_AGENT = "HomeServer-personal-hub (single household, 10-minute poll)"
TIMEOUT_SECONDS = 15.0
PAGE_LIMIT = 200

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class FjordFetchError(Exception):
    """The DMI feed could not be reached or returned an unusable payload."""


@dataclass(frozen=True)
class FjordObservation:
    station: str
    parameter: str  # sea_reg (water level, cm) | tw (water temperature, deg C)
    value: float
    time: datetime  # timezone-aware UTC


def parse_stations(text: str) -> dict[str, tuple[str, ...]]:
    """'20302:sea_reg,20423:sea_reg+tw' -> {'20302': ('sea_reg',), '20423': ('sea_reg', 'tw')}."""
    stations: dict[str, tuple[str, ...]] = {}
    for part in text.split(","):
        if not part.strip():
            continue
        station, sep, params = part.strip().partition(":")
        wanted = tuple(p.strip() for p in params.split("+") if p.strip())
        if not sep or not station.strip() or not wanted:
            raise ValueError(f"bad fjord station entry: {part!r}")
        stations[station.strip()] = wanted
    return stations


async def fetch_station(
    client: httpx.AsyncClient,
    station: str,
    parameters: tuple[str, ...],
    *,
    now: datetime,
    max_age: timedelta,
) -> list[FjordObservation]:
    """One request for the station's observations of the last `max_age` (all parameters)."""
    params = {
        "stationId": station,
        "datetime": f"{(now - max_age).strftime('%Y-%m-%dT%H:%M:%SZ')}/..",
        "sortorder": "observed,DESC",
        "limit": str(PAGE_LIMIT),
    }
    try:
        response = await client.get(OBSERVATION_URL, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise FjordFetchError(
            f"DMI request for {station} failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise FjordFetchError(f"DMI request for {station} failed: {type(exc).__name__}") from None
    except ValueError as exc:
        raise FjordFetchError(f"DMI returned a non-JSON body for {station}") from exc
    return parse_observations(body, set(parameters), now=now, max_age=max_age)


def parse_observations(
    body: object, parameters: set[str], *, now: datetime, max_age: timedelta
) -> list[FjordObservation]:
    """Wanted parameters only; values older than `max_age` are dropped (an empty list is fine)."""
    if not isinstance(body, dict) or not isinstance(body.get("features"), list):
        raise FjordFetchError("DMI feed has an unknown layout")
    found: list[FjordObservation] = []
    for feature in body["features"]:
        props = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(props, dict):
            raise FjordFetchError(f"DMI feature is unusable: {feature!r}"[:200])
        if "parameterId" not in props:
            raise FjordFetchError(f"DMI feature is unusable: {feature!r}"[:200])
        if props["parameterId"] not in parameters:
            continue
        obs = _parse_props(props)
        if now - obs.time <= max_age:
            found.append(obs)
    return found


def _parse_props(props: dict[str, Any]) -> FjordObservation:
    try:
        time = datetime.fromisoformat(str(props["observed"]))
        value = props["value"]
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise TypeError("value is not a number")
        station = str(props["stationId"])
        parameter = str(props["parameterId"])
    except (KeyError, ValueError, TypeError):
        raise FjordFetchError(f"DMI observation is unusable: {props!r}"[:200]) from None
    if time.tzinfo is None:
        time = time.replace(tzinfo=UTC)
    return FjordObservation(station, parameter, float(value), time.astimezone(UTC))
