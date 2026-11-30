import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

# NOAA SWPC's planetary Kp index with its 3-day forecast (no key, one small JSON file).
KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
TIMEOUT_SECONDS = 15.0
STATUSES = frozenset({"observed", "estimated", "predicted"})

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class SpaceWeatherFetchError(Exception):
    """The Kp feed could not be reached or returned an unusable payload."""


@dataclass(frozen=True)
class KpSlot:
    time: datetime  # start of the 3-hour slot, timezone-aware UTC
    kp: float
    status: str  # observed | estimated | predicted
    noaa_scale: str | None  # G1..G5 storm scale, when NOAA gives one


async def fetch_kp(client: httpx.AsyncClient) -> list[KpSlot]:
    try:
        response = await client.get(KP_URL)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise SpaceWeatherFetchError(
            f"Kp request failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise SpaceWeatherFetchError(f"Kp request failed: {type(exc).__name__}") from None
    except ValueError as exc:
        raise SpaceWeatherFetchError("Kp feed returned a non-JSON body") from exc
    return parse_kp(body)


def parse_kp(body: object) -> list[KpSlot]:
    """Parse either layout: a header row plus rows (list of lists), or a list of objects."""
    if not isinstance(body, list) or not body:
        raise SpaceWeatherFetchError("Kp feed is empty or not a list")
    rows: list[dict[str, Any]]
    if all(isinstance(r, dict) for r in body):
        rows = list(body)
    elif all(isinstance(r, list) for r in body):
        header = [str(h) for h in body[0]]
        rows = [dict(zip(header, r, strict=False)) for r in body[1:]]
    else:
        raise SpaceWeatherFetchError("Kp feed has an unknown layout")
    slots = [_parse_row(r) for r in rows]
    if not slots:
        raise SpaceWeatherFetchError("Kp feed has no data rows")
    return slots


def _parse_row(row: dict[str, Any]) -> KpSlot:
    try:
        time = datetime.fromisoformat(str(row["time_tag"]))
        kp = float(row["kp"])
    except (KeyError, ValueError, TypeError):
        raise SpaceWeatherFetchError(f"Kp row is unusable: {row!r}"[:200]) from None
    if time.tzinfo is None:
        time = time.replace(tzinfo=UTC)
    status = row.get("observed")
    if status not in STATUSES or not 0 <= kp <= 9:
        raise SpaceWeatherFetchError(f"Kp row is unusable: {row!r}"[:200])
    scale = row.get("noaa_scale")
    return KpSlot(time.astimezone(UTC), kp, str(status), str(scale) if scale else None)
