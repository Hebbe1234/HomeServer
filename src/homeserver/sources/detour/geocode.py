"""One-time Nominatim geocoding of shop names (#1553).

Polite by design: a generic User-Agent without personal data, at most one request per second,
only for a name never seen before (hits are kept forever, misses for 30 days), Denmark only.
Never a bulk run: callers hand in one new name at a time.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta

import httpx

from homeserver.core.clock import Clock
from homeserver.sources.detour.matcher import normalise_payee
from homeserver.store.models import PlaceRow
from homeserver.store.repo import Repository

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "HomeServerBot/1.0 (personal hub)"
MISS_TTL = timedelta(days=30)
MIN_INTERVAL_SECONDS = 1.0
TIMEOUT_SECONDS = 15.0

Sleep = Callable[[float], Awaitable[None]]
_last_request: float = 0.0


class GeocodeError(Exception):
    """Nominatim could not be reached or returned an unusable response (not cached)."""


async def _throttle(sleep: Sleep) -> None:
    global _last_request
    loop = asyncio.get_running_loop()
    wait = _last_request + MIN_INTERVAL_SECONDS - loop.time()
    if wait > 0:
        await sleep(wait)
    _last_request = loop.time()


async def _lookup(client: httpx.AsyncClient, name: str, sleep: Sleep) -> tuple[float, float] | None:
    await _throttle(sleep)
    try:
        response = await client.get(
            NOMINATIM_URL,
            params={"q": name, "format": "jsonv2", "limit": "1", "countrycodes": "dk"},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise GeocodeError(f"geocoding failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise GeocodeError(f"geocoding failed: {type(exc).__name__}") from None
    except ValueError:
        raise GeocodeError("geocoding returned a non-JSON body") from None
    if not isinstance(body, list):
        raise GeocodeError("geocoding returned an unexpected body")
    if not body:
        return None
    try:
        return float(body[0]["lat"]), float(body[0]["lon"])
    except (KeyError, TypeError, ValueError):
        raise GeocodeError("geocoding result has no usable coordinates") from None


async def ensure_place(
    repo: Repository,
    client: httpx.AsyncClient,
    clock: Clock,
    name: str,
    source: str,
    sleep: Sleep = asyncio.sleep,
) -> PlaceRow | None:
    """The place for a payee or shop name; geocodes only when it is new (or a miss > 30 days old).

    Returns None when the name is empty or Nominatim does not know it. The caller commits.
    """
    norm = normalise_payee(name)
    if not norm:
        return None
    now = clock.now()
    place = repo.get_place(norm)
    if place is not None and (place.lat is not None or now - place.geocoded_at < MISS_TTL):
        return place if place.lat is not None else None
    found = await _lookup(client, norm, sleep)
    lat, lon = found if found is not None else (None, None)
    return repo.save_place(norm, name.strip(), source, lat, lon, now)
