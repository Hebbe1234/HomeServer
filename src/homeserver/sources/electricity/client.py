import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

# Energi Data Service dataset "DayAheadPrices" (15-minute MTU since Oct 2025). Per record:
# TimeUTC (naive ISO, UTC), PriceArea, DayAheadPriceDKK and DayAheadPriceEUR (per MWh).
ENERGI_DATA_URL = "https://api.energidataservice.dk/dataset/DayAheadPrices"
TIMEOUT_SECONDS = 10.0
KWH_PER_MWH = 1000.0
MAX_RECORDS = 1000

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class ElectricityFetchError(Exception):
    """Energi Data Service could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class PricePoint:
    hour_start: datetime  # timezone-aware UTC; start of the delivery period as delivered
    dkk_per_kwh: float


async def fetch_prices(
    client: httpx.AsyncClient, area: str, start: datetime, end: datetime
) -> list[PricePoint]:
    """Day-ahead prices for [start, end) in the price area, ascending by time."""
    params = {
        "start": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M"),
        "end": end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M"),
        "filter": json.dumps({"PriceArea": [area]}),
        "sort": "TimeUTC asc",
        "limit": str(MAX_RECORDS),
    }
    try:
        response = await client.get(ENERGI_DATA_URL, params=params)
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise ElectricityFetchError(
            f"energi data service request failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise ElectricityFetchError(
            f"energi data service request failed: {type(exc).__name__}"
        ) from None
    except ValueError as exc:
        raise ElectricityFetchError("energi data service returned a non-JSON body") from exc
    return _parse(body)


def _parse(body: object) -> list[PricePoint]:
    records = body.get("records") if isinstance(body, dict) else None
    if not isinstance(records, list):
        raise ElectricityFetchError("energi data service response has no 'records' list")
    points: list[PricePoint] = []
    for record in records:
        if not isinstance(record, dict):
            raise ElectricityFetchError("energi data service record is not an object")
        missing = [k for k in ("TimeUTC", "DayAheadPriceDKK") if record.get(k) is None]
        if missing:
            raise ElectricityFetchError(
                f"energi data service record missing fields: {', '.join(missing)}"
            )
        try:
            # TimeUTC is a naive ISO timestamp in UTC.
            hour_start = datetime.fromisoformat(record["TimeUTC"]).replace(tzinfo=UTC)
            price = float(record["DayAheadPriceDKK"]) / KWH_PER_MWH
        except (TypeError, ValueError) as exc:
            raise ElectricityFetchError(
                f"energi data service record has malformed fields: {exc}"
            ) from exc
        points.append(PricePoint(hour_start, price))
    return points
