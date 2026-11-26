import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

# The programme (Musikkens Hus and Aalborg Symfoniorkester) is rendered in the browser from one
# JSON call the site's own calendar page makes. Each result is one production with a list of dates.
SITE = "https://musikkenshus.dk"
FEED_URL = f"{SITE}/dwapi/query?QueryName=All%20events&RepositoryName=Content&PageSize=1000"
VENUE = "Musikkens Hus"
FEED_TIMEOUT_SECONDS = 60.0  # about 3 MB
_PRICE_KEYS = (
    "CustomEventPriceUnitPrice",
    "CustomEventPriceAPrice",
    "CustomEventPriceBPrice",
    "CustomEventPriceCPrice",
    "CustomEventPriceDPrice",
    "CustomEventPriceEPrice",
)


def _json_list(value: object) -> list[Any]:
    try:
        parsed = json.loads(str(value or "[]"))
    except ValueError:
        return []
    return parsed if isinstance(parsed, list) else []


def _lowest_price(value: object) -> float | None:
    prices: list[float] = []
    for row in _json_list(value):
        if not isinstance(row, dict):
            continue
        for key in _PRICE_KEYS:
            try:
                price = float(str(row.get(key)))
            except ValueError:
                continue
            if price > 0:
                prices.append(price)
    return min(prices) if prices else None


def parse_feed(body: object, tz: ZoneInfo) -> list[Event]:
    """One Event per production date. Bad rows are skipped; a changed layout raises."""
    results = body.get("results") if isinstance(body, dict) else None
    if not isinstance(results, list):
        raise AdapterError("musikkens_hus feed layout changed: results missing")
    events: list[Event] = []
    for row in results:
        if not isinstance(row, dict):
            continue
        title = str(row.get("Event_Name") or "").strip()
        if not title:
            continue
        page = row.get("Event_SearchFriendlyUrl")
        page_url = f"{SITE}{page}" if isinstance(page, str) and page.startswith("/") else None
        price = _lowest_price(row.get("Event_PricesJson"))
        for date in _json_list(row.get("Event_DateJson")):
            if not isinstance(date, dict):
                continue
            try:
                start = datetime.fromisoformat(str(date.get("CustomEventDate"))).replace(tzinfo=tz)
            except ValueError:
                continue
            ticket = str(date.get("CustomTicketLink") or "").strip()
            events.append(
                Event(
                    kind="concert",
                    title=title,
                    venue=VENUE,
                    start=start,
                    url=ticket or page_url,
                    provider="musikkens_hus",
                    own_link=not ticket,
                    price=price,
                )
            )
    return events


class MusikkensHusAdapter:
    name = "musikkens_hus"  # scraper: the default of one run per day applies

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        try:
            response = await client.get(
                FEED_URL, follow_redirects=True, timeout=FEED_TIMEOUT_SECONDS
            )
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"musikkens_hus request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"musikkens_hus request failed: {type(exc).__name__}") from None
        except ValueError:
            raise AdapterError("musikkens_hus returned a non-JSON body") from None
        return parse_feed(body, self._tz)
