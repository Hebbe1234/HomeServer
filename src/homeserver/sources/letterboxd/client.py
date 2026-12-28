import html
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date

import httpx

# Letterboxd per-user RSS feed. Diary items carry letterboxd:* and tmdb:* namespaced fields;
# lists and other items have no watchedDate and are skipped.
FEED_URL = "https://letterboxd.com/{username}/rss/"
TIMEOUT_SECONDS = 10.0
MAX_REVIEW_CHARS = 1000
NS = {"letterboxd": "https://letterboxd.com", "tmdb": "https://themoviedb.org"}
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_TAG_RE = re.compile(r"<[^>]+>")
_PARAGRAPH_RE = re.compile(r"<p>(.*?)</p>", re.S)

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class LetterboxdFetchError(Exception):
    """The Letterboxd feed could not be fetched or parsed."""


@dataclass(frozen=True)
class FilmEntry:
    guid: str
    title: str
    year: int | None
    watched_date: date
    rating: float | None  # 0.5-5.0
    rewatch: bool
    review_text: str | None
    tmdb_id: int | None
    link: str


def valid_username(username: str) -> bool:
    return _USERNAME_RE.match(username) is not None


async def fetch_diary(client: httpx.AsyncClient, username: str) -> list[FilmEntry]:
    """Diary entries from the user's public RSS feed, newest first as delivered."""
    if not _USERNAME_RE.match(username):
        raise LetterboxdFetchError("letterboxd username is not valid")
    try:
        response = await client.get(
            FEED_URL.format(username=username),
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": "Mozilla/5.0 (HomeServer)"},
        )
        response.raise_for_status()
        text = response.text
    except httpx.HTTPStatusError as exc:
        raise LetterboxdFetchError(
            f"letterboxd request failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise LetterboxdFetchError(f"letterboxd request failed: {type(exc).__name__}") from None
    return parse_diary(text)


def parse_diary(text: str) -> list[FilmEntry]:
    # Reject DOCTYPE/entity declarations outright so no entity expansion or external fetch happens.
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise LetterboxdFetchError("letterboxd feed contains a DOCTYPE, refusing to parse")
    try:
        root = ET.fromstring(text)  # noqa: S314 - DOCTYPE/ENTITY rejected above
    except ET.ParseError:
        raise LetterboxdFetchError("letterboxd feed is not valid XML") from None
    channel = root.find("channel") if root.tag == "rss" else None
    if channel is None:
        raise LetterboxdFetchError("letterboxd response is not an RSS feed")
    entries: list[FilmEntry] = []
    for item in channel.findall("item"):
        entry = _parse_item(item)
        if entry is not None:
            entries.append(entry)
    return entries


def _field(item: ET.Element, path: str) -> str | None:
    value = item.findtext(path, namespaces=NS)
    return value.strip() if value and value.strip() else None


def _parse_item(item: ET.Element) -> FilmEntry | None:
    watched = _field(item, "letterboxd:watchedDate")
    title = _field(item, "letterboxd:filmTitle")
    guid = _field(item, "guid")
    if watched is None or title is None or guid is None:
        return None  # a list or other non-diary item
    try:
        watched_date = date.fromisoformat(watched)
        year_text = _field(item, "letterboxd:filmYear")
        rating_text = _field(item, "letterboxd:memberRating")
        tmdb_text = _field(item, "tmdb:movieId")
        year = int(year_text) if year_text else None
        rating = float(rating_text) if rating_text else None
        tmdb_id = int(tmdb_text) if tmdb_text else None
    except ValueError:
        return None
    return FilmEntry(
        guid=guid,
        title=title,
        year=year,
        watched_date=watched_date,
        rating=rating,
        rewatch=(_field(item, "letterboxd:rewatch") or "").lower() == "yes",
        review_text=_review_text(item.findtext("description")),
        tmdb_id=tmdb_id,
        link=_field(item, "link") or "",
    )


def _review_text(description: str | None) -> str | None:
    """Plain text of the review paragraphs; None for poster-only or 'Watched on ...' entries."""
    if not description:
        return None
    paragraphs = []
    for raw in _PARAGRAPH_RE.findall(description):
        text = html.unescape(_TAG_RE.sub("", raw)).strip()
        if text and not text.startswith("Watched on "):
            paragraphs.append(text)
    if not paragraphs:
        return None
    return " ".join(paragraphs)[:MAX_REVIEW_CHARS]
