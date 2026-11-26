import html
import re
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

# Visit Aalborg is Enjoy Nordjylland's Aalborg site. Only this server-rendered page is read:
# its robots.txt disallows `/api/*`, so the calendar's own JSON is never called.
EVENTS_URL = "https://www.enjoynordjylland.dk/nordjylland/oplevelser/begivenheder-i-nordjylland"
VENUE = "Visit Aalborg"
PROVIDER = "visit_aalborg"
_CARD = re.compile(r'(?=<div class="transition hover:border-foreground)')
_DATES = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})(?:\s*[\u2013-]\s*(\d{2})\.(\d{2})\.(\d{4}))?$")


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", text)).split())


def parse_events(page: str, tz: ZoneInfo, now: datetime) -> list[Event]:
    """Aalborg events from the calendar's server-rendered cards (only the first few are in the
    HTML, the rest load through the disallowed API). Ended events are left out."""
    cards = _CARD.split(page)[1:]
    if not cards:
        raise AdapterError("visit aalborg: no events found, the layout may have changed")
    today = now.astimezone(tz)
    events: list[Event] = []
    for card in cards:
        title_m = re.search(r"<h3[^>]*>(.*?)</h3>", card, re.S)
        paras = [_clean(p) for p in re.findall(r"<p(?:\s[^>]*)?>(.*?)</p>", card, re.S)]
        link = re.search(r'<a href="([^"]+)" class="full-size-link"', card)
        # The date line is the first paragraph that looks like one; a location line may precede it
        # (some cards have none) and the last card runs on into the page footer.
        found = next(((i, m) for i, p in enumerate(paras) if (m := _DATES.match(p))), None)
        if not title_m or found is None:
            raise AdapterError("visit aalborg: unreadable event, the layout may have changed")
        at, date_m = found
        place = paras[at - 1] if at > 0 else ""
        if place and not place.lower().startswith("aalborg"):
            continue  # the calendar covers eastern North Jutland
        d1, m1, y1, d2, m2, y2 = date_m.groups()
        try:
            start = datetime(int(y1), int(m1), int(d1), tzinfo=tz)
            end = datetime(int(y2 or y1), int(m2 or m1), int(d2 or d1), 23, 59, tzinfo=tz)
        except ValueError:
            raise AdapterError(
                "visit aalborg: unreadable dates, the layout may have changed"
            ) from None
        if end < today:
            continue
        events.append(
            Event(
                kind="other",
                title=_clean(title_m.group(1)),
                venue=VENUE,
                start=start,
                end=end,
                url=link.group(1) if link else None,
                provider=PROVIDER,
                own_link=False,  # an aggregator: the venue's own page wins when deduping
            )
        )
    return events


class VisitAalborgAdapter:
    name = PROVIDER
    min_interval_minutes = 1440  # HTML scraper: once a day

    def __init__(self, tz: ZoneInfo, now: Callable[[], datetime] | None = None) -> None:
        self._tz = tz
        self._now = now or (lambda: datetime.now(tz))

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        try:
            response = await client.get(EVENTS_URL, follow_redirects=True)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"visit aalborg request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"visit aalborg request failed: {type(exc).__name__}") from None
        return parse_events(response.text, self._tz, self._now())
