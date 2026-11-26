import re
from datetime import date, datetime, time
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.whats_on.event import Event
from homeserver.sources.whats_on.skraaen import AdapterError

# Only the /biografer/ pages: robots.txt disallows /showtime/, /order/ and /search/, and the
# /screening/ links are stored as ticket links but never fetched.
CINEMAS = (
    "https://www.nfbio.dk/biografer/aalborg-kennedy",
    "https://www.nfbio.dk/biografer/aalborg-city-syd",
)
PROVIDER = "nordisk_film"
_TIME = re.compile(r"^(\d{1,2})\.(\d{2})$")
_FORMAT = re.compile(r"^[23]D$")


def _classes(attrs: list[tuple[str, str | None]]) -> set[str]:
    return set((dict(attrs).get("class") or "").split())


class _Page(HTMLParser):
    """Collects (title, venue, date, room, time, version, url) rows from a program page."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict[str, str]] = []
        self._title = ""
        self._venue = ""
        self._day = ""
        self._cur: dict[str, str] | None = None
        self._grab: str | None = None  # field being collected: title, venue, day, room, ...
        self._depth = 0  # nesting of the element being collected
        self._buf: list[str] = []
        self._in_cinema_name = False
        self._in_wrapper = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = _classes(attrs)
        if self._grab is not None:
            self._depth += 1
            return
        if tag == "article" and "node--type-movie" in classes:
            self._title = ""
        elif tag == "span" and "field--name-title" in classes and not self._title:
            self._start("title")
        elif tag == "div" and "cinema-shows-wrapper" in classes:
            self._venue = ""
            self._in_wrapper = True
        elif tag == "div" and "cinema-name" in classes and self._in_wrapper and not self._venue:
            self._in_cinema_name = True
        elif tag == "a" and self._in_cinema_name:
            self._start("venue")
        elif tag == "time":
            self._day = dict(attrs).get("datetime") or ""
        elif tag == "a" and "movies-screenings-button-link" in classes:
            self._cur = {
                "title": self._title,
                "venue": self._venue,
                "day": self._day,
                "url": dict(attrs).get("href") or "",
            }
            self.rows.append(self._cur)
        elif tag == "div" and self._cur is not None:
            for field in ("room", "time", "version"):
                if field in classes:
                    self._start(field)

    def _start(self, field: str) -> None:
        self._grab, self._depth, self._buf = field, 1, []

    def handle_endtag(self, tag: str) -> None:
        if self._grab is None:
            return
        self._depth -= 1
        if self._depth > 0:
            return
        text = " ".join("".join(self._buf).split())
        field, self._grab = self._grab, None
        if field == "title":
            self._title = text
        elif field == "venue":
            self._venue, self._in_cinema_name = text, False
        elif self._cur is not None:
            self._cur[field] = text

    def handle_data(self, data: str) -> None:
        if self._grab is not None:
            self._buf.append(data)


def _split_version(version: str) -> tuple[bool | None, str | None, list[str]]:
    three_d: bool | None = None
    language: list[str] = []
    tags: list[str] = []
    for part in (p.strip() for p in version.split(",")):
        if not part:
            continue
        if _FORMAT.match(part):
            three_d = part == "3D"
        elif "tale" in part.lower() or "tekst" in part.lower():
            language.append(part)
        else:
            tags.append(part)
    return three_d, ", ".join(language) or None, tags


def parse_program(html: str, tz: ZoneInfo) -> list[Event]:
    """One film Event per screening on a cinema's program page.

    All or nothing: a screening we cannot read means the layout changed, so the whole page is
    rejected rather than partly stored.
    """
    page = _Page()
    page.feed(html)
    page.close()
    if not page.rows:
        raise AdapterError("nordisk_film page has no screenings (layout changed or blocked)")
    events: list[Event] = []
    for row in page.rows:
        match = _TIME.match(row.get("time", ""))
        try:
            day = date.fromisoformat(row["day"])
            if match is None:
                raise ValueError
            start = datetime.combine(day, time(int(match[1]), int(match[2])), tzinfo=tz)
        except ValueError:
            raise AdapterError("nordisk_film screening has an unreadable date or time") from None
        if not row["title"] or not row["venue"]:
            raise AdapterError("nordisk_film screening has no title or cinema name")
        three_d, language, tags = _split_version(row.get("version", ""))
        extra: dict[str, object] = {"room": row.get("room") or None}
        if tags:
            extra["tags"] = tags
        events.append(
            Event(
                kind="film",
                title=row["title"],
                venue=row["venue"],
                start=start,
                url=row["url"] or None,
                provider=PROVIDER,
                own_link=True,
                language=language,
                three_d=three_d,
                extra=extra,
            )
        )
    return events


class NordiskFilmAdapter:
    name = PROVIDER
    min_interval_minutes = 1440  # HTML scraper: at most once a day

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        events: list[Event] = []
        for url in CINEMAS:  # one request per page, one after the other
            try:
                # The first visit goes through a city-select redirect that sets a cookie.
                response = await client.get(url, follow_redirects=True)
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise AdapterError(
                    f"nordisk_film request failed: HTTP {exc.response.status_code}"
                ) from None
            except httpx.HTTPError as exc:
                raise AdapterError(f"nordisk_film request failed: {type(exc).__name__}") from None
            events.extend(parse_program(response.text, self._tz))
        return events
