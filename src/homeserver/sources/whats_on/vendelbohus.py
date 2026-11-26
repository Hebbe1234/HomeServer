import json
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

BASE_URL = "https://vendelbohus.dk"
PAGE_URL = f"{BASE_URL}/det-sker/"
VENUE = "Vendelbohus"
TIMEOUT_SECONDS = 20.0

_KINDS = {"musik": "concert", "teater": "theatre"}
_BLOB = re.compile(r"window\.__EVENTS__\s*=\s*(\[.*?\])\s*;?\s*</script>", re.S)


def _start(item: dict[str, Any], tz: ZoneInfo) -> datetime:
    """`eventDate` carries the day; the time of day is in `eventTime` (its date part is junk)."""
    day = datetime.fromisoformat(item["eventDate"])
    clock = datetime.fromisoformat(item["eventTime"])
    if clock.hour or clock.minute:
        return day.replace(hour=clock.hour, minute=clock.minute, tzinfo=tz)
    return day.replace(tzinfo=tz)


def parse_page(page: str, tz: ZoneInfo) -> list[Event]:
    """The events JSON blob embedded in the /det-sker/ page. Anything unreadable raises so no
    half-parsed data is written."""
    match = _BLOB.search(page)
    if match is None:
        raise AdapterError("vendelbohus page has no events blob (layout changed or blocked)")
    try:
        items = json.loads(match.group(1))
        events: list[Event] = []
        for item in items:
            organiser = (item.get("organizer") or {}).get("name")
            title = str(item["name"]).strip()
            if not title:
                raise ValueError("empty title")
            events.append(
                Event(
                    kind=_KINDS.get(str(item.get("kategori", "")).casefold(), "other"),
                    title=title,
                    venue=VENUE if organiser in (None, VENUE) else f"{VENUE}: {organiser}",
                    start=_start(item, tz),
                    url=BASE_URL + item["route"]["path"],
                    provider="vendelbohus",
                    own_link=True,
                )
            )
    except (ValueError, KeyError, TypeError, AttributeError):
        raise AdapterError("vendelbohus events blob is unreadable (layout changed)") from None
    if not events:
        raise AdapterError("vendelbohus page has no events (layout changed or blocked)")
    return events


class VendelbohusAdapter:
    name = "vendelbohus"
    min_interval_minutes = 1440  # HTML scraper: at most once a day

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        try:
            response = await client.get(PAGE_URL, follow_redirects=True, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"vendelbohus request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"vendelbohus request failed: {type(exc).__name__}") from None
        return parse_page(response.text, self._tz)
