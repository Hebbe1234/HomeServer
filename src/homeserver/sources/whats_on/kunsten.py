import html
import re
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

BASE = "https://www.kunsten.dk"
CALENDAR_URL = f"{BASE}/kalender-36"
EXHIBITIONS_URL = f"{BASE}/udstillinger-16"
VENUE = "Kunsten"
PROVIDER = "kunsten"
_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"], 1
    )
}
_DATE = re.compile(r"^(\d{1,2})\.\s*([a-zæøå]{3})\w*\.?\s+(\d{4})$", re.IGNORECASE)
_TIME = re.compile(r"^(\d{1,2}):(\d{2})$")
_ARTICLE = re.compile(r'<article class="node node--type-event[^"]*">(.*?)</article>', re.S)


def _text(block: str, cls: str) -> str | None:
    m = re.search(rf'class="{cls}"[^>]*>(.*?)</(?:div|span)>', block, re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else None


def _title(block: str) -> str | None:
    m = re.search(r"field--name-title[^>]*>(.*?)</span>", block, re.S)
    return html.unescape(m.group(1)).strip() if m else None


def _href(block: str) -> str | None:
    m = re.search(r'<a href="(/[^"]+)"', block)
    return BASE + m.group(1) if m else None


def _day(text: str | None) -> tuple[int, int, int] | None:
    m = _DATE.match(text or "")
    if not m or m.group(2).lower() not in _MONTHS:
        return None
    return int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1))


def _clock(text: str | None) -> tuple[int, int] | None:
    m = _TIME.match(text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def parse_calendar(page: str, tz: ZoneInfo) -> list[Event]:
    """One `other` event per calendar row (start and end time). A bad row fails the page."""
    blocks = _ARTICLE.findall(page)
    if not blocks:
        raise AdapterError("kunsten calendar: no events found, the layout may have changed")
    events: list[Event] = []
    for block in blocks:
        day = _day(_text(block, "event-start-date"))
        start_t = _clock(_text(block, "event-start-time"))
        end_t = _clock(_text(block, "event-end-time"))
        title = _title(block)
        if day is None or start_t is None or not title:
            raise AdapterError("kunsten calendar: unreadable row, the layout may have changed")
        start = datetime(*day, *start_t, tzinfo=tz)
        end = datetime(*day, *end_t, tzinfo=tz) if end_t and end_t > start_t else None
        events.append(
            Event(
                kind="other",
                title=title,
                venue=VENUE,
                start=start,
                end=end,
                url=_href(block),
                provider=PROVIDER,
                own_link=True,
            )
        )
    return events


def parse_exhibitions(page: str, tz: ZoneInfo, now: datetime) -> list[Event]:
    """Exhibitions with a start and end date; ended ones and open-ended ones are left out."""
    blocks = _ARTICLE.findall(page)
    if not blocks:
        raise AdapterError("kunsten exhibitions: no entries found, the layout may have changed")
    events: list[Event] = []
    for block in blocks:
        title = _title(block)
        start_day = _day(_text(block, "event-start-date"))
        end_text = _text(block, "event-end-date")
        if end_text is None:  # no end date: permanent or open-ended, nothing to show
            continue
        end_day = _day(end_text)
        if not title or start_day is None or end_day is None:
            raise AdapterError("kunsten exhibitions: unreadable entry, the layout may have changed")
        end = datetime(*end_day, 23, 59, tzinfo=tz)
        if end < now:
            continue
        events.append(
            Event(
                kind="exhibition",
                title=title,
                venue=VENUE,
                start=datetime(*start_day, tzinfo=tz),
                end=end,
                url=_href(block),
                provider=PROVIDER,
                own_link=True,
            )
        )
    return events


class KunstenAdapter:
    name = PROVIDER
    min_interval_minutes = 1440  # HTML scraper: once a day

    def __init__(self, tz: ZoneInfo, now: Callable[[], datetime] | None = None) -> None:
        self._tz = tz
        self._now = now or (lambda: datetime.now(tz))

    async def _get(self, client: httpx.AsyncClient, url: str) -> str:
        try:
            response = await client.get(url, follow_redirects=True)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(f"kunsten request failed: HTTP {exc.response.status_code}") from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"kunsten request failed: {type(exc).__name__}") from None
        return response.text

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        calendar = await self._get(client, CALENDAR_URL)
        exhibitions = await self._get(client, EXHIBITIONS_URL)
        # Parse both before returning anything: a failure on either page yields no half data.
        return parse_calendar(calendar, self._tz) + parse_exhibitions(
            exhibitions, self._tz, self._now()
        )
