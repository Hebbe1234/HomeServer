import asyncio
import html
import re
from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event, dedupe
from homeserver.sources.whats_on.skraaen import AdapterError

# Aalborg Bibliotekerne's own programme (server-rendered, one card per event). The site's
# robots.txt asks for a 10 s crawl delay; we make two requests a day, 10 s apart.
BASE_URL = "https://www.aalborgbibliotekerne.dk"
PAGE_URL = f"{BASE_URL}/arrangementer"
PROVIDER = "aalborgbibliotekerne"
TIMEOUT_SECONDS = 20.0
MAX_PAGES = 4
PAUSE_SECONDS = 10.0

_CARD = re.compile(r'<li class="content-list__item\b[^>]*>(.*?)</li>', re.S)
_HREF = re.compile(r'<a\b[^>]*\bhref="(/[^"]+)"')
# Repeat dates of a recurring event come as a compact "stacked" card with its own class names.
_TITLE = re.compile(r'<h2 class="(?:content-list-item__title|hide-visually)"[^>]*>(.*?)</h2>', re.S)
_TAG = re.compile(r'class="tag--small[^"]*"[^>]*>\s*([^<]*?)\s*<', re.S)
_BRANCH = re.compile(
    r'content-list-item-stacked__location">(.*?)</p>|'
    r'content-list-item__content-bottom-container__item">(?:\s*<svg.*?</svg>)?\s*([^<\s][^<]*?)\s*</div>',
    re.S,
)
_RANGE = re.compile(r'<time datetime="(\d{4}-\d\d-\d\dT[^"/]+)(?:/(\d{4}-\d\d-\d\dT[^"]+))?"')
_PRICE = re.compile(r'content-list-item__content__price">\s*([^<]*?)\s*<', re.S)
_PAGER = re.compile(r'href="\?page=(\d+)"')
_NUMBER = re.compile(r"\d+")


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", text)).split())


def _audience(tag: str | None, path: str) -> str | None:
    folded = (tag or "").casefold()
    if "børn" in folded or "/born/" in path:
        return "children"
    if "voksne" in folded or "/voksne/" in path:
        return "adults"
    return None


def _price(text: str | None) -> tuple[bool, float | None]:
    """(free, lowest price in DKK). A card without a price text is not claimed to be free."""
    if not text:
        return False, None
    if "gratis" in text.casefold():
        return True, None
    numbers = [int(n) for n in _NUMBER.findall(text)]
    return False, float(min(numbers)) if numbers else None


def _card(block: str, tz: ZoneInfo) -> Event:
    href = _HREF.search(block)
    title = _TITLE.search(block)
    when = _RANGE.search(block)
    branch = _BRANCH.search(block)
    if href is None or title is None or when is None or branch is None:
        raise ValueError("card without link, title, branch or time")
    name = _clean(title.group(1))
    branch_name = _clean(branch.group(1) or branch.group(2))
    if not name or not branch_name:
        raise ValueError("empty title or branch")
    start = datetime.fromisoformat(when.group(1)).astimezone(tz)
    end = datetime.fromisoformat(when.group(2)).astimezone(tz) if when.group(2) else None
    tag = _TAG.search(block)
    price_text = _PRICE.search(block)
    free, price = _price(price_text.group(1) if price_text else None)
    return Event(
        kind="library",
        title=name,
        venue=branch_name,
        start=start,
        end=end,
        url=BASE_URL + href.group(1),
        provider=PROVIDER,
        own_link=True,
        price=price,
        extra={
            "branch": branch_name,
            "audience": _audience(tag.group(1) if tag else None, href.group(1)),
            "free": free,
        },
    )


def parse_page(
    page: str,
    tz: ZoneInfo,
    *,
    exclude_children: bool = True,
    branches: Sequence[str] = (),
) -> list[Event]:
    """The event cards of one listing page. Anything unreadable raises so no half-parsed data is
    written. Children's events and branches matching none of `branches` (case-insensitive part of
    the name, when given) are dropped."""
    blocks = _CARD.findall(page)
    if not blocks:
        raise AdapterError("aalborgbibliotekerne page has no events (layout changed or blocked)")
    try:
        events = [_card(block, tz) for block in blocks]
    except (ValueError, KeyError, TypeError):
        raise AdapterError("aalborgbibliotekerne cards are unreadable (layout changed)") from None
    wanted = {b.casefold() for b in branches}
    return [
        e
        for e in events
        if not (exclude_children and e.extra["audience"] == "children")
        and (not wanted or any(w in str(e.extra["branch"]).casefold() for w in wanted))
    ]


class AalborgBibliotekerneAdapter:
    name = "aalborgbibliotekerne"
    min_interval_minutes = 1440  # HTML scraper: at most once a day

    def __init__(
        self,
        tz: ZoneInfo,
        *,
        exclude_children: bool = True,
        branches: Sequence[str] = (),
        pause_seconds: float = PAUSE_SECONDS,
    ) -> None:
        self._tz = tz
        self._exclude_children = exclude_children
        self._branches = branches
        self._pause = pause_seconds

    async def _get(self, client: httpx.AsyncClient, page: int) -> str:
        try:
            response = await client.get(
                PAGE_URL,
                params={"page": page} if page else None,
                follow_redirects=True,
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise AdapterError(
                f"aalborgbibliotekerne request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            raise AdapterError(
                f"aalborgbibliotekerne request failed: {type(exc).__name__}"
            ) from None
        return response.text

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        events: list[Event] = []
        page = 0
        for _ in range(MAX_PAGES):
            text = await self._get(client, page)
            if page == 0 or _CARD.search(text):
                events += parse_page(
                    text,
                    self._tz,
                    exclude_children=self._exclude_children,
                    branches=self._branches,
                )
            following = [int(n) for n in _PAGER.findall(text) if int(n) > page]
            if not following:
                break
            page = min(following)
            await asyncio.sleep(self._pause)
        return dedupe(events)
