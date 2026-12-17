import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

from homeserver.sources.edition.client import (
    MAX_FEED_BYTES,
    USER_AGENT,
    FeedError,
    _clean_link,
    _parse_date,
)

MARKER_KINDS = ("category", "title_prefix")


@dataclass(frozen=True)
class Marker:
    """How a feed flags a breaking item: an item `category` or a `title_prefix` (config-driven).

    There is deliberately no heuristic: only a marker the owner has confirmed for that feed
    (see docs/news-sources.md) makes an item breaking.
    """

    kind: str
    value: str


@dataclass(frozen=True)
class NewsFeed:
    name: str
    url: str
    marker: Marker


@dataclass(frozen=True)
class BreakingItem:
    """Headline, link, outlet and time only: no summary or body is kept."""

    source: str
    title: str
    link: str
    published: datetime  # timezone-aware UTC


@dataclass(frozen=True)
class NewsFeedResult:
    items: list[BreakingItem] | None  # None: 304 Not Modified, nothing new
    etag: str | None
    last_modified: str | None


def parse_news_feeds_config(raw: str) -> list[NewsFeed]:
    """Parse `HOMESERVER_NEWS_FEEDS`: a JSON list of {name, url, marker: "kind:value"}."""
    if not raw.strip():
        return []
    try:
        data: Any = json.loads(raw)
    except json.JSONDecodeError:
        raise ValueError("news feeds config is not valid JSON") from None
    if not isinstance(data, list):
        raise ValueError("news feeds config must be a JSON list")
    feeds: list[NewsFeed] = []
    for entry in data:
        if not isinstance(entry, dict):
            raise ValueError("each news feed must be an object")
        name, url, marker = entry.get("name"), entry.get("url"), entry.get("marker")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("news feed needs a name")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise ValueError(f"news feed {name} needs an http(s) url")
        if not isinstance(marker, str) or ":" not in marker:
            raise ValueError(f"news feed {name} needs a marker like category:Breaking")
        kind, _, value = marker.partition(":")
        if kind not in MARKER_KINDS or not value.strip():
            raise ValueError(f"news feed {name} has an unsupported marker")
        feeds.append(NewsFeed(name.strip(), url, Marker(kind, value.strip())))
    return feeds


async def fetch_news_feed(
    client: httpx.AsyncClient, feed: NewsFeed, etag: str | None, last_modified: str | None
) -> NewsFeedResult:
    """One conditional GET: sends If-None-Match / If-Modified-Since when known; 304 gives None."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/rss+xml, text/xml"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    try:
        response = await client.get(feed.url, headers=headers, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise FeedError(f"{feed.name} feed request failed: {type(exc).__name__}") from None
    if response.status_code == 304:
        return NewsFeedResult(None, etag, last_modified)
    if response.status_code != 200:
        raise FeedError(f"{feed.name} feed request failed: HTTP {response.status_code}")
    if len(response.content) > MAX_FEED_BYTES:
        raise FeedError(f"{feed.name} feed is unreasonably large")
    return NewsFeedResult(
        parse_news_feed(feed, response.content),
        response.headers.get("etag"),
        response.headers.get("last-modified"),
    )


def parse_news_feed(feed: NewsFeed, content: bytes) -> list[BreakingItem]:
    """The items the feed's own marker flags as breaking (undated items are skipped)."""
    if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        raise FeedError(f"{feed.name} feed has a DOCTYPE or ENTITY, refused")
    try:
        root = ET.fromstring(content.lstrip(b"\xef\xbb\xbf"))  # noqa: S314 - rejected above
    except ET.ParseError:
        raise FeedError(f"{feed.name} feed is not valid XML") from None
    if root.tag != "rss":
        raise FeedError(f"{feed.name} feed is not an RSS feed")
    items: list[BreakingItem] = []
    for node in root.iter("item"):
        title = (node.findtext("title") or "").strip()
        if feed.marker.kind == "category":
            wanted = feed.marker.value.casefold()
            marked = any((c.text or "").strip().casefold() == wanted for c in node.iter("category"))
        else:
            marked = title.startswith(feed.marker.value)
            if marked:
                title = title[len(feed.marker.value) :].strip()
        link = _clean_link((node.findtext("link") or "").strip())
        published = _parse_date(node.findtext("pubDate"))
        if not marked or not title or not link or published is None:
            continue
        items.append(BreakingItem(feed.name, title, link, published))
    return items
