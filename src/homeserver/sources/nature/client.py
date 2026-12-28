import logging
import math
from dataclasses import dataclass
from datetime import date

import httpx

# GBIF's open occurrence search (no key). It aggregates iNaturalist, DanBIF and other
# citizen-science observations; recent data lags by about ten days.
GBIF_URL = "https://api.gbif.org/v1/occurrence/search"
SPECIES_URL = "https://api.gbif.org/v1/species"  # /{key}/vernacularNames: names per language
BIRDS_CLASS_KEY = 212  # Aves
TIMEOUT_SECONDS = 20.0
PAGE_SIZE = 300  # GBIF's maximum
MAX_PAGES = 50  # a safety stop: 15 000 observations in two weeks is far beyond a 10 km circle
KM_PER_DEGREE = 111.32
EARTH_RADIUS_KM = 6371.0

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class NatureFetchError(Exception):
    """GBIF could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class Occurrence:
    key: int
    species: str
    latitude: float
    longitude: float
    day: date
    species_key: int | None = None


def bounding_box(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    """(south, north, west, east) of the square around home with half-side `radius_km`."""
    dlat = radius_km / KM_PER_DEGREE
    dlon = radius_km / (KM_PER_DEGREE * max(math.cos(math.radians(lat)), 0.01))
    return lat - dlat, lat + dlat, max(lon - dlon, -180.0), min(lon + dlon, 180.0)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


async def fetch_occurrences(
    client: httpx.AsyncClient,
    lat: float,
    lon: float,
    radius_km: float,
    start: date,
    end: date,
    page_size: int = PAGE_SIZE,
) -> list[Occurrence]:
    """Bird observations by people inside the bounding box between start and end (inclusive),
    all pages, each observation once."""
    south, north, west, east = bounding_box(lat, lon, radius_km)
    params: dict[str, str | int] = {
        "classKey": BIRDS_CLASS_KEY,
        "basisOfRecord": "HUMAN_OBSERVATION",
        "hasCoordinate": "true",
        "occurrenceStatus": "PRESENT",
        "decimalLatitude": f"{south:.5f},{north:.5f}",
        "decimalLongitude": f"{west:.5f},{east:.5f}",
        "eventDate": f"{start.isoformat()},{end.isoformat()}",
        "limit": page_size,
    }
    found: dict[int, Occurrence] = {}
    offset = 0
    for _ in range(MAX_PAGES):
        body = await _get_page(client, {**params, "offset": offset})
        results = body.get("results")
        if not isinstance(results, list):
            raise NatureFetchError("GBIF response has no 'results' list")
        for item in results:
            occurrence = _parse(item)
            if occurrence is not None:
                found.setdefault(occurrence.key, occurrence)
        if body.get("endOfRecords") is not False or not results:
            break
        offset += len(results)
    return list(found.values())


async def fetch_danish_name(client: httpx.AsyncClient, species_key: int) -> str | None:
    """The Danish (GBIF language code "dan") vernacular name of a species, or None when GBIF has
    none or cannot be reached; a missing name must never fail the whole fetch."""
    try:
        response = await client.get(
            f"{SPECIES_URL}/{species_key}/vernacularNames", params={"limit": 200}
        )
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    results = body.get("results") if isinstance(body, dict) else None
    if not isinstance(results, list):
        return None
    for item in results:
        if isinstance(item, dict) and item.get("language") == "dan":
            name = item.get("vernacularName")
            if isinstance(name, str) and name.strip():
                return name.strip()
    return None


async def _get_page(client: httpx.AsyncClient, params: dict[str, str | int]) -> dict[str, object]:
    try:
        response = await client.get(GBIF_URL, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise NatureFetchError(f"GBIF request failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise NatureFetchError(f"GBIF request failed: {type(exc).__name__}") from None
    except ValueError as exc:
        raise NatureFetchError("GBIF returned a non-JSON body") from exc
    if not isinstance(body, dict):
        raise NatureFetchError("GBIF returned an unexpected body")
    return body


def _parse(item: object) -> Occurrence | None:
    """None for observations that cannot be placed: no species, coordinates or date."""
    if not isinstance(item, dict):
        return None
    key, species = item.get("key"), item.get("species")
    lat, lon = item.get("decimalLatitude"), item.get("decimalLongitude")
    if not isinstance(key, int) or not isinstance(species, str) or not species:
        return None
    if not isinstance(lat, int | float) or not isinstance(lon, int | float):
        return None
    try:
        day = date.fromisoformat(str(item["eventDate"])[:10])
    except (KeyError, ValueError):
        return None
    species_key = item.get("speciesKey")
    return Occurrence(
        key,
        species,
        float(lat),
        float(lon),
        day,
        species_key if isinstance(species_key, int) else None,
    )
