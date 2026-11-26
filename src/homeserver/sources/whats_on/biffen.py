from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

# Biffen's showtimes are not on biffen.eu (it embeds the ebillet ticket app). That app loads
# one public JSON call with every ebillet cinema; the key is a public token in the app's own script.
FEED_URL = (
    "https://bio.ebillet.dk/systemnative/export.asmx/GetEventsALLJson"
    "?Key=RGVubmUgdG9rZW4gZ2l2ZXIgYWRnYW5nIHRpbCBhbGxlIGZvcmVzdGlsbGluZ2Vy"
    "&Debug=0&ForceLoad=0&prettyJSON=0&GetCasheLoadTimes=0&movieId=0"
)
ORGANIZER_NO = 168
VENUE = "Biffen"
DETAIL_URL = "https://biffen.eu/filmdetaljer?movieId={movie_id}"
FEED_TIMEOUT_SECONDS = 60.0  # the feed covers all of Denmark (about 8 MB)


def _price(value: object) -> float | None:
    try:
        price = float(str(value))
    except ValueError:
        return None
    return price if price > 0 else None


def _duration(value: object) -> timedelta | None:
    try:
        hours, minutes, seconds = (int(part) for part in str(value).split(":"))
    except ValueError:
        return None
    delta = timedelta(hours=hours, minutes=minutes, seconds=seconds)
    return delta if delta > timedelta(0) else None


def parse_feed(body: object, tz: ZoneInfo) -> list[Event]:
    """Biffen's screenings from the ebillet feed. Bad rows are skipped; a changed layout raises."""
    if not isinstance(body, dict):
        raise AdapterError("biffen feed is not an object")
    organizers, movies, rows = body.get("organizers"), body.get("movies"), body.get("events")
    if not (isinstance(organizers, list) and isinstance(movies, list) and isinstance(rows, list)):
        raise AdapterError("biffen feed layout changed: organizers, movies or events missing")
    if not any(isinstance(o, dict) and o.get("_no") == ORGANIZER_NO for o in organizers):
        raise AdapterError("biffen feed layout changed: organizer not found")
    by_id: dict[Any, dict[str, Any]] = {
        m["_no"]: m for m in movies if isinstance(m, dict) and "_no" in m
    }
    events: list[Event] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("_organizerNo") != ORGANIZER_NO:
            continue
        web = row.get("webEnable")
        if isinstance(web, dict) and web.get("_show") == 0:
            continue
        movie = by_id.get(row.get("_movieNo"))
        if movie is None:
            continue
        title = str(movie.get("name") or "").strip()
        try:
            start = datetime.fromisoformat(str(row.get("dateTime")))
        except ValueError:
            continue
        if not title:
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=tz)
        length = _duration(row.get("duration"))
        events.append(
            Event(
                kind="film",
                title=title,
                venue=VENUE,
                start=start,
                end=start + length if length else None,
                url=DETAIL_URL.format(movie_id=movie["_no"]),
                provider="biffen",
                own_link=True,
                three_d=str(movie.get("dimension")) == "3",
                price=_price(row.get("minPrice")),
            )
        )
    return events


class BiffenAdapter:
    name = "biffen"  # scraper: the default of one run per day applies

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
            raise AdapterError(f"biffen request failed: HTTP {exc.response.status_code}") from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"biffen request failed: {type(exc).__name__}") from None
        except ValueError:
            raise AdapterError("biffen returned a non-JSON body") from None
        return parse_feed(body, self._tz)
