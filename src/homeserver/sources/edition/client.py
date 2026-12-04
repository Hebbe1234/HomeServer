import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

# Honest identification, as in docs/news-sources.md. No paywall workarounds: only the public feed.
USER_AGENT = "HomeServerBot/1.0 (personal hub)"
TIMEOUT_SECONDS = 20.0
MAX_ITEMS = 60
MAX_FEED_BYTES = 2_000_000

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class FeedError(Exception):
    """One outlet's feed could not be fetched or parsed."""


@dataclass(frozen=True)
class FeedItem:
    """A headline. Title, link, outlet and time only: no summary or body is kept."""

    outlet: str
    guid: str
    title: str
    link: str
    published: datetime | None  # timezone-aware UTC


@dataclass(frozen=True)
class FeedResult:
    items: list[FeedItem] | None  # None: 304 Not Modified, nothing new
    etag: str | None


async def fetch_feed(
    client: httpx.AsyncClient, outlet: str, url: str, etag: str | None = None
) -> FeedResult:
    """One conditional GET of an RSS feed. Sends If-None-Match when an ETag is known."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/rss+xml, text/xml"}
    if etag:
        headers["If-None-Match"] = etag
    try:
        response = await client.get(url, headers=headers, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise FeedError(f"{outlet} feed request failed: {type(exc).__name__}") from None
    if response.status_code == 304:
        return FeedResult(None, etag)
    if response.status_code != 200:
        raise FeedError(f"{outlet} feed request failed: HTTP {response.status_code}")
    if len(response.content) > MAX_FEED_BYTES:
        raise FeedError(f"{outlet} feed is unreasonably large")
    return FeedResult(parse_feed(outlet, response.content), response.headers.get("etag"))


def parse_feed(outlet: str, content: bytes) -> list[FeedItem]:
    if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        raise FeedError(f"{outlet} feed has a DOCTYPE or ENTITY, refused")
    try:
        root = ET.fromstring(content.lstrip(b"\xef\xbb\xbf"))  # noqa: S314 - rejected above
    except ET.ParseError:
        raise FeedError(f"{outlet} feed is not valid XML") from None
    if root.tag != "rss":
        raise FeedError(f"{outlet} feed is not an RSS feed")
    items: list[FeedItem] = []
    for node in root.iter("item"):
        title = (node.findtext("title") or "").strip()
        link = _clean_link((node.findtext("link") or "").strip())
        if not title or not link:
            continue
        guid = (node.findtext("guid") or "").strip() or link
        items.append(FeedItem(outlet, guid, title, link, _parse_date(node.findtext("pubDate"))))
        if len(items) >= MAX_ITEMS:
            break
    return items


def _clean_link(link: str) -> str:
    """Drop tracking parameters (utm_*) so the stored link is the plain article address."""
    if not link.startswith(("http://", "https://")):
        return ""
    parts = urlsplit(link)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
    return urlunsplit(parts._replace(query=urlencode(query)))


def _parse_date(text: str | None) -> datetime | None:
    if not text or not text.strip():
        return None
    value = text.strip()
    if value.endswith(" Z"):  # Nordjyske writes "... 15:02:45 Z", which email.utils rejects
        value = value[:-2] + " +0000"
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
