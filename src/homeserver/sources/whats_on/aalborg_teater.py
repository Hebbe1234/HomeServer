import html
import re
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

LIST_URL = "https://aalborgteater.dk/forestillinger/"
VENUE = "Aalborg Teater"
PROVIDER = "aalborg_teater"
_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "januar",
            "februar",
            "marts",
            "april",
            "maj",
            "juni",
            "juli",
            "august",
            "september",
            "oktober",
            "november",
            "december",
        ],
        1,
    )
}
_TILE = re.compile(r'<div class="event-tile[^"]*">(.*?)</article>', re.S)
_DAY = r"(\d{1,2})\.\s*([a-zæøå]+)(?:\s+(\d{4}))?"
_RANGE = re.compile(rf"^{_DAY}(?:\s*[\u2013-]\s*{_DAY})?$", re.IGNORECASE)


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", text)).split())


def _dates(text: str, today: datetime) -> tuple[datetime, datetime] | None:
    """`19. november - 19. december 2026`, `27. november 2026 - 14. juni 2027` or `3. april 2027`.

    The year is only guaranteed on the last date; a first date without one is the same year,
    or the year before when that would put it after the end (a run over New Year).
    """
    m = _RANGE.match(text)
    if not m:
        return None
    d1, mon1, y1, d2, mon2, y2 = m.groups()
    if d2 is None:  # a single day carries its own year
        d2, mon2, y2 = d1, mon1, y1
    if mon1.lower() not in _MONTHS or mon2.lower() not in _MONTHS or y2 is None:
        return None
    try:
        end = datetime(int(y2), _MONTHS[mon2.lower()], int(d2), 23, 59, tzinfo=today.tzinfo)
        year1 = int(y1) if y1 else end.year
        start = datetime(year1, _MONTHS[mon1.lower()], int(d1), tzinfo=today.tzinfo)
        if start > end and y1 is None:
            start = start.replace(year=year1 - 1)
    except ValueError:
        return None
    return (start, end) if start <= end else None


def parse_listing(page: str, tz: ZoneInfo, now: datetime) -> list[Event]:
    """One `theatre` event per production, spanning its run. Over runs and runs without dates are
    left out. The per-show times sit behind the ticket shop's own script, which we do not call."""
    blocks = _TILE.findall(page)
    if not blocks:
        raise AdapterError("aalborg teater: no productions found, the layout may have changed")
    today = now.astimezone(tz)
    events: list[Event] = []
    for block in blocks:
        title_m = re.search(r"show_name[^>]*>(.*?)</h2>", block, re.S)
        date_m = re.search(r'show_date">(.*?)</p>', block, re.S)
        title = _clean(title_m.group(1)) if title_m else ""
        if not title:
            raise AdapterError("aalborg teater: unreadable production, the layout may have changed")
        if date_m is None:  # announced without dates yet
            continue
        span = _dates(_clean(date_m.group(1)), today)
        if span is None:
            raise AdapterError("aalborg teater: unreadable dates, the layout may have changed")
        start, end = span
        if end < today:
            continue
        link = re.search(r'<a href="([^"]+)" class="event-tile-link"', block)
        events.append(
            Event(
                kind="theatre",
                title=title,
                venue=VENUE,
                start=start,
                end=end,
                url=link.group(1) if link else None,
                provider=PROVIDER,
                own_link=True,
            )
        )
    return events


class AalborgTeaterAdapter:
    name = PROVIDER
    min_interval_minutes = 1440  # HTML scraper: once a day

    def __init__(self, tz: ZoneInfo, now: Callable[[], datetime] | None = None) -> None:
        self._tz = tz
        self._now = now or (lambda: datetime.now(tz))

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        try:
            response = await client.get(LIST_URL, follow_redirects=True)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"aalborg teater request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"aalborg teater request failed: {type(exc).__name__}") from None
        return parse_listing(response.text, self._tz, self._now())
