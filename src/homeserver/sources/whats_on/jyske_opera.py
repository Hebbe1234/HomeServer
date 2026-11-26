from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

BASE_URL = "https://jyske-opera.dk"
# The JSON the site's own calendar page loads (no HTML scraping needed).
FEED_URL = f"{BASE_URL}/endpoints-niks-pille/getdates?show=all"


def _text(value: object) -> str:
    return str(value).strip() if isinstance(value, str) else ""


def parse_feed(body: object, tz: ZoneInfo) -> list[Event]:
    """Det Jyske Opera's calendar JSON. Bad rows are skipped; an unusable layout raises."""
    if not isinstance(body, list) or not body or not isinstance(body[0], dict):
        raise AdapterError("jyske_opera feed has an unexpected layout")
    rows = body[0].get("dates")
    if not isinstance(rows, list) or not rows:
        raise AdapterError("jyske_opera feed has no dates list")
    events: list[Event] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        # Shows carry the production title; side events ("arrangement") are named by `name`.
        title = _text(row.get("title")) if row.get("arrangement") != "event" else ""
        title = title or _text(row.get("name")) or _text(row.get("title"))
        location = row.get("location")
        venue = _text(location.get("name")) if isinstance(location, dict) else ""
        try:
            start = datetime.fromisoformat(_text(row.get("datetime"))).replace(tzinfo=tz)
        except ValueError:
            continue
        if not title or not venue:
            continue
        page = _text(row.get("url"))
        url = _text(row.get("ticketurl")) or (BASE_URL + page if page.startswith("/") else None)
        events.append(
            Event(
                kind="theatre",
                title=title,
                venue=venue,
                start=start,
                url=url,
                provider="jyske_opera",
                own_link=False,
            )
        )
    if not events:
        raise AdapterError("jyske_opera feed had rows but none could be parsed")
    return events


class JyskeOperaAdapter:
    name = "jyske_opera"
    min_interval_minutes = 1440  # owner rule: at most once a day

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        try:
            response = await client.get(FEED_URL, follow_redirects=True)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"jyske_opera request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"jyske_opera request failed: {type(exc).__name__}") from None
        except ValueError:
            raise AdapterError("jyske_opera returned a non-JSON body") from None
        return parse_feed(body, self._tz)
