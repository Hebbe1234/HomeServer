import html
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

CALENDAR_URL = "https://nordkraft.dk/kalender.aspx"
VENUE = "Nordkraft"
WINDOW_DAYS = 30
TIMEOUT_SECONDS = 20.0

# Organisers with their own adapter: skipped here so nothing is listed twice.
_COVERED = {"skraaen", "biffen"}
_KINDS = {
    "teater nordkraft": "theatre",
    "den rytmiske i nordkraft": "concert",
    "kulturforeningen baghuset": "concert",
    "dgi nordjylland": "sport",
    "dgi huset nordkraft": "sport",
}

_ROW = re.compile(r'<div class="enEvent item_\d+"[^>]*>(.*?)(?=<div class="enEvent item_|\Z)', re.S)
_SPAN = re.compile(
    r'<span class="(enEventDato|enEventTid|thumbBillede|enEventAuthor)">(.*?)</span>', re.S
)
_LINK = re.compile(r'class="enEventLink"[^>]*href="([^"]+)"')
_DATE = re.compile(r"^(\d{1,2})\.(\d{1,2})$")
_TIME = re.compile(r"^(\d{1,2})[.:](\d{2})(?: til (\d{1,2})[.:](\d{2}))?$")


def _fold(text: str) -> str:
    return text.casefold().replace("å", "aa").replace("ø", "o").replace("æ", "ae")


def parse_calendar(page: str, tz: ZoneInfo, today: date) -> list[Event]:
    """Nordkraft's calendar page (old ASP.NET HTML). The page shows day.month only, so the year
    is inferred from `today`. Any unreadable row raises so no half-parsed data is written."""
    rows = _ROW.findall(page)
    if not rows:
        raise AdapterError("nordkraft page has no events (layout changed or blocked)")
    events: list[Event] = []
    for row in rows:
        fields = {
            k: html.unescape(re.sub(r"<[^>]+>", "", v)).strip() for k, v in _SPAN.findall(row)
        }
        organiser = fields.get("enEventAuthor", "")
        title = fields.get("thumbBillede", "")
        d = _DATE.match(fields.get("enEventDato", ""))
        t = _TIME.match(fields.get("enEventTid", ""))
        if not (d and t and title and organiser):
            raise AdapterError("nordkraft event row is unreadable (layout changed)")
        if _fold(organiser) in _COVERED:
            continue
        day, month = int(d.group(1)), int(d.group(2))
        try:
            year = today.year + (1 if (month, day) < (today.month, today.day) else 0)
            start = datetime(year, month, day, int(t.group(1)), int(t.group(2)), tzinfo=tz)
            end = (
                datetime(year, month, day, int(t.group(3)), int(t.group(4)), tzinfo=tz)
                if t.group(3)
                else None
            )
        except ValueError:
            raise AdapterError("nordkraft event row has an invalid date or time") from None
        link = _LINK.search(row)
        events.append(
            Event(
                kind=_KINDS.get(_fold(organiser), "other"),
                title=title,
                venue=f"{VENUE}: {organiser}",
                start=start,
                end=end,
                url=html.unescape(link.group(1)) if link else CALENDAR_URL,
                provider="nordkraft",
                own_link=link is not None,
            )
        )
    return events


class NordkraftAdapter:
    name = "nordkraft"
    min_interval_minutes = 1440  # HTML scraper: at most once a day

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        today = datetime.now(self._tz).date()
        end = today + timedelta(days=WINDOW_DAYS)
        params = {"start": today.strftime("%d-%m-%Y"), "end": end.strftime("%d-%m-%Y")}
        try:
            response = await client.get(
                CALENDAR_URL, params=params, follow_redirects=True, timeout=TIMEOUT_SECONDS
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"nordkraft request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise AdapterError(f"nordkraft request failed: {type(exc).__name__}") from None
        return parse_calendar(response.text, self._tz, today)
