from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

# Opdag Danmark is a regional events aggregator. Its listing page loads more events from the
# site's own JSON endpoint (30 per page), which is what this adapter reads: a handful of pages.
API_URL = "https://www.opdagdanmark.dk/api/events/"
POSTCODES = "9000-9100,9400"  # Aalborg and surroundings
WINDOW_DAYS = 90
MAX_PAGES = 5
TIMEOUT_SECONDS = 20.0

# Category (lower case) to our kind; first match in this order wins, unknown becomes `other`.
_KINDS = (
    ("teater", "theatre"),
    ("musik", "concert"),
    ("koncert", "concert"),
    ("festival", "festival"),
    ("markeder", "market"),
    ("marked", "market"),
    ("kunst", "exhibition"),
    ("udstilling", "exhibition"),
    ("sport", "sport"),
    ("film", "film"),
)


def _kind(cats: list[Any]) -> str:
    lowered = {str(c).casefold() for c in cats}
    for cat, kind in _KINDS:
        if cat in lowered:
            return kind
    return "other"


def _moment(day: object, clock: object, tz: ZoneInfo) -> datetime:
    parsed = datetime.fromisoformat(f"{day}T{clock or '00:00'}")
    return parsed.replace(tzinfo=tz)


def parse_page(body: object, tz: ZoneInfo) -> list[Event]:
    """One Event per listing. Any unreadable row raises so no half-parsed data is written."""
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise AdapterError("opdagdanmark layout changed: items missing")
    events: list[Event] = []
    for row in items:
        try:
            title = str(row["title"]).strip()
            venue = str(row.get("venue") or "").strip()
            start = _moment(row["start"], row.get("time"), tz)
            end = None
            if row.get("end") and (row["end"] != row["start"] or row.get("endTime") != row["time"]):
                end = _moment(row["end"], row.get("endTime") or row.get("time"), tz)
            if not title or (end is not None and end < start):
                raise ValueError("empty title or reversed times")
            cats = row.get("cats") or []
            url = str(row.get("url") or row.get("ticket") or "").strip() or None
        except (KeyError, TypeError, ValueError, AttributeError):
            raise AdapterError("opdagdanmark event row is unreadable (layout changed)") from None
        events.append(
            Event(
                kind=_kind(cats),
                title=title,
                venue=venue,
                start=start,
                end=end,
                url=url,
                provider="opdagdanmark",
                own_link=False,  # an aggregator: venue adapters' own links win when deduping
            )
        )
    return events


class OpdagDanmarkAdapter:
    name = "opdagdanmark"
    min_interval_minutes = 1440  # HTML/JSON scraper: at most once a day

    def __init__(self, tz: ZoneInfo, today: Callable[[], date] | None = None) -> None:
        self._tz = tz
        self._today = today or (lambda: datetime.now(tz).date())

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        today = self._today()
        params = {
            "from": today.isoformat(),
            "to": (today + timedelta(days=WINDOW_DAYS)).isoformat(),
            "postcodes": POSTCODES,
            "lang": "da",
        }
        events: list[Event] = []
        page, total_pages = 1, 1
        while page <= min(total_pages, MAX_PAGES):
            try:
                response = await client.get(
                    API_URL,
                    params={**params, "page": str(page)},
                    follow_redirects=True,
                    timeout=TIMEOUT_SECONDS,
                )
                response.raise_for_status()
                body = response.json()
            except httpx.HTTPStatusError as exc:
                raise AdapterError(
                    f"opdagdanmark request failed: HTTP {exc.response.status_code}"
                ) from None
            except (httpx.HTTPError, ValueError) as exc:
                raise AdapterError(f"opdagdanmark request failed: {type(exc).__name__}") from None
            events.extend(parse_page(body, self._tz))
            pages = body.get("totalPages")
            total_pages = pages if isinstance(pages, int) else 1
            page += 1
        return events
