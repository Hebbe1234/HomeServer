from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event

FEED_URL = "https://skraaen.dk/wp-json/skraaen/v2/get-event-feed"
VENUE = "Skraaen"
TIMEOUT_SECONDS = 20.0


class AdapterError(Exception):
    """A provider could not be reached or returned an unusable response."""


def _price(value: object) -> float | None:
    try:
        return float(str(value)) if value not in (None, "") else None
    except ValueError:
        return None


def parse_feed(body: object, tz: ZoneInfo) -> list[Event]:
    """Skraaen's own event feed (undocumented JSON the site calls). Bad rows are skipped."""
    if not isinstance(body, list):
        raise AdapterError("skraaen feed is not a list")
    events: list[Event] = []
    for row in body:
        if not isinstance(row, dict):
            continue
        title = str(row.get("event_title") or "").strip()
        try:
            start = datetime.strptime(str(row.get("start")), "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz)
        except ValueError:
            continue
        if not title:
            continue
        url = str(row.get("ticket_url") or row.get("event_url") or "") or None
        events.append(
            Event(
                kind="concert",
                title=title,
                venue=VENUE,
                start=start,
                url=url,
                provider="skraaen",
                own_link=True,
                price=_price(row.get("min_price")),
            )
        )
    return events


class SkraaenAdapter:
    name = "skraaen"
    min_interval_minutes = 360  # a plain JSON feed: keep the six hour rhythm

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        try:
            response = await client.get(FEED_URL, follow_redirects=True)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(f"skraaen request failed: HTTP {exc.response.status_code}") from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"skraaen request failed: {type(exc).__name__}") from None
        except ValueError:
            raise AdapterError("skraaen returned a non-JSON body") from None
        return parse_feed(body, self._tz)
