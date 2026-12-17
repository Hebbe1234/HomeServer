import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from homeserver.sources.edition.client import FeedError
from homeserver.sources.news.client import (
    Marker,
    NewsFeed,
    fetch_news_feed,
    parse_news_feed,
    parse_news_feeds_config,
)
from homeserver.sources.news.source import NewsSource

URL = "https://news.example/feed"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def rss(*items: str) -> str:
    return (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>'
        + "".join(items)
        + "</channel></rss>"
    )


def item(title: str, link: str, minutes_ago: int | None, category: str | None = None) -> str:
    cat = f"<category>{category}</category>" if category else ""
    date = ""
    if minutes_ago is not None:
        when = NOW - timedelta(minutes=minutes_ago)
        date = f"<pubDate>{when.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate>"
    return (
        f"<item><title>{title}</title><link>{link}</link><guid>{link}</guid>{cat}{date}"
        "<description>BODY</description></item>"
    )


CATEGORY = Marker("category", "Breaking")
PREFIX = Marker("title_prefix", "BREAKING:")


def feed(marker: Marker = CATEGORY) -> NewsFeed:
    return NewsFeed("Testavisen", URL, marker)


def test_only_marked_items_are_breaking() -> None:
    body = rss(
        item("Ordinary", "https://news.example/1", 5, "Erhverv"),
        item("Big thing", "https://news.example/2", 7, "breaking"),
        item("Plain", "https://news.example/3", 9),
    ).encode()
    items = parse_news_feed(feed(), body)
    assert [i.title for i in items] == ["Big thing"]
    assert items[0].link == "https://news.example/2"
    assert not hasattr(items[0], "description")


def test_title_prefix_marker_is_stripped_from_title() -> None:
    body = rss(
        item("BREAKING: Bridge closed", "https://news.example/1", 5),
        item("Breaking down the budget", "https://news.example/2", 5),
    ).encode()
    items = parse_news_feed(feed(PREFIX), body)
    assert [i.title for i in items] == ["Bridge closed"]


def test_config_parses_json_and_rejects_bad_markers() -> None:
    raw = json.dumps(
        [
            {"name": "A", "url": URL, "marker": "category:Breaking"},
            {"name": "B", "url": URL, "marker": "title_prefix:LIVE:"},
        ]
    )
    feeds = parse_news_feeds_config(raw)
    assert feeds[0].marker == Marker("category", "Breaking")
    assert feeds[1].marker == Marker("title_prefix", "LIVE:")
    assert parse_news_feeds_config("") == []
    assert parse_news_feeds_config("  ") == []
    for bad in (
        "not json",
        '{"a": 1}',
        json.dumps([{"name": "A", "url": URL, "marker": "heuristic:x"}]),
        json.dumps([{"name": "A", "url": URL}]),
        json.dumps([{"name": "A", "url": URL, "marker": "category:"}]),
        json.dumps([{"name": "A", "url": "ftp://x", "marker": "category:x"}]),
    ):
        with pytest.raises(ValueError):
            parse_news_feeds_config(bad)


def make(feeds: list[NewsFeed] | None = None) -> NewsSource:
    src = NewsSource(feeds or [feed()], 3, 20, clock=lambda: NOW)
    return src


@respx.mock
async def test_fetch_stores_one_record_per_breaking_item_keyed_by_link() -> None:
    respx.get(URL).respond(
        200,
        text=rss(
            item("Big", "https://news.example/2", 7, "Breaking"),
            item("Ordinary", "https://news.example/3", 2, "Erhverv"),
        ),
    )
    records = await make().fetch()
    assert len(records) == 1
    rec = records[0]
    assert (rec.source, rec.kind, rec.external_id) == ("news", "breaking", "https://news.example/2")
    assert rec.payload["title"] == "Big"
    assert rec.payload["source"] == "Testavisen"
    assert rec.payload["link"] == "https://news.example/2"
    assert rec.observed_at == NOW - timedelta(minutes=7)
    assert rec.payload["published"] == (NOW - timedelta(minutes=7)).isoformat()


@respx.mock
async def test_three_hour_cutoff_and_missing_dates() -> None:
    respx.get(URL).respond(
        200,
        text=rss(
            item("Fresh", "https://news.example/1", 179, "Breaking"),
            item("Old", "https://news.example/2", 181, "Breaking"),
            item("Undated", "https://news.example/3", None, "Breaking"),
        ),
    )
    records = await make().fetch()
    assert [r.payload["title"] for r in records] == ["Fresh"]


@respx.mock
async def test_conditional_headers_and_304() -> None:
    route = respx.get(URL)
    route.side_effect = [
        httpx.Response(
            200,
            text=rss(item("Big", "https://news.example/2", 7, "Breaking")),
            headers={"ETag": 'W/"a"', "Last-Modified": "Thu, 17 Dec 2026 11:50:00 GMT"},
        ),
        httpx.Response(304),
    ]
    src = make()
    assert len(await src.fetch()) == 1
    assert await src.fetch() == []
    second = route.calls[1].request
    assert second.headers["If-None-Match"] == 'W/"a"'
    assert second.headers["If-Modified-Since"] == "Thu, 17 Dec 2026 11:50:00 GMT"
    assert "HomeServerBot" in second.headers["User-Agent"]
    assert src.partial_error is None


@respx.mock
async def test_dead_feed_fails_the_run_so_the_source_goes_stale() -> None:
    respx.get(URL).respond(500)
    with pytest.raises(FeedError):
        await make().fetch()


@respx.mock
async def test_one_failing_feed_does_not_block_the_other() -> None:
    respx.get(URL).respond(200, text=rss(item("Big", "https://news.example/2", 7, "Breaking")))
    respx.get("https://other.example/f").respond(503)
    src = make([feed(), NewsFeed("Other", "https://other.example/f", CATEGORY)])
    records = await src.fetch()
    assert len(records) == 1
    assert src.partial_error is not None and "Other" in src.partial_error


@respx.mock
async def test_fetch_news_feed_non_rss_is_an_error() -> None:
    respx.get(URL).respond(200, text="<html></html>")
    async with httpx.AsyncClient() as client:
        with pytest.raises(FeedError):
            await fetch_news_feed(client, feed(), None, None)


def _names(**extra: object) -> list[str]:
    from homeserver.core.config import Settings
    from homeserver.main import default_registry

    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )
    return [s.name for s in default_registry(settings).all()]


def test_not_registered_by_default_or_with_bad_config() -> None:
    assert "news" not in _names()
    assert "news" not in _names(news_feeds="not json")


def test_registered_when_a_feed_is_configured() -> None:
    raw = json.dumps([{"name": "A", "url": URL, "marker": "category:Breaking"}])
    assert "news" in _names(news_feeds=raw)
