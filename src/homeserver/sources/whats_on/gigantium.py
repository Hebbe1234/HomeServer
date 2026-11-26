import html
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

# The Events Calendar plugin's public REST feed behind gigantium.dk/kalender.
EVENTS_URL = "https://gigantium.dk/wp-json/tribe/events/v1/events"
VENUE = "Gigantium"
WINDOW_DAYS = 60
PER_PAGE = 100
TIMEOUT_SECONDS = 20.0

# Swimming lessons, sauna sessions and club training (svoemmehal, wellness, none) are facility
# opening hours, not events: only the hall categories are kept (also asked for in the
# query, or the daily sessions would fill the page).
_KEPT = {"storhallen", "skoejtehal", "idraetshallen", "andet"}


def _time(value: str, tz: ZoneInfo) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz)


def parse_events(body: Any, tz: ZoneInfo) -> list[Event]:
    """One event per hall listing. Any unreadable row fails the whole page."""
    try:
        events: list[Event] = []
        for row in body["events"]:
            slugs = {str(c["slug"]) for c in row.get("categories") or []}
            if not slugs & _KEPT:
                continue
            title = html.unescape(str(row["title"])).strip()
            start = _time(str(row["start_date"]), tz)
            end = _time(str(row["end_date"]), tz) if row.get("end_date") else None
            events.append(
                Event(
                    kind="sport" if " vs" in title.casefold() else "other",
                    title=title,
                    venue=VENUE,
                    start=start,
                    end=end if end and end > start else None,
                    url=str(row["url"]),
                    provider="gigantium",
                )
            )
    except (KeyError, TypeError, ValueError):
        raise AdapterError("gigantium feed has an unexpected shape (layout changed)") from None
    return events


class GigantiumAdapter:
    name = "gigantium"
    min_interval_minutes = 1440  # at most once a day

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        today = datetime.now(self._tz).date()
        params: dict[str, str | int] = {
            "per_page": PER_PAGE,
            "categories": ",".join(sorted(_KEPT)),
            "start_date": today.isoformat(),
            "end_date": (today + timedelta(days=WINDOW_DAYS)).isoformat(),
        }
        try:
            response = await client.get(EVENTS_URL, params=params, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"gigantium request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"gigantium request failed: {type(exc).__name__}") from None
        except ValueError:
            raise AdapterError(
                "gigantium response is not JSON (blocked or layout changed)"
            ) from None
        return parse_events(body, self._tz)
