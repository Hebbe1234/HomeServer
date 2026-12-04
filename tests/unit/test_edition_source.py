from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from homeserver.sources.edition.client import FeedError, parse_feed
from homeserver.sources.edition.source import EditionSource

DR_URL = "https://dr.example/feed"
NJ_URL = "https://nj.example/feed"


def rss(*items: str) -> str:
    return (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>'
        + "".join(items)
        + "</channel></rss>"
    )


DR_ITEM = (
    "<item><title>Dronning aabner udstilling</title><link>https://dr.example/a/1</link>"
    "<guid>dr-1</guid><pubDate>Fri, 04 Dec 2026 06:30:00 +0100</pubDate>"
    "<description>FULL BODY TEXT</description></item>"
)
NJ_ITEM = (
    "<item><guid isPermaLink='false'>nj-1</guid>"
    "<link>https://nj.example/n/2?utm_source=nyheder&amp;utm_medium=rss&amp;id=7</link>"
    "<title>Havnen faar ny kaj</title><description>Body</description>"
    "<pubDate>Fri, 04 Dec 2026 05:02:45 Z</pubDate></item>"
)


def make(clock: datetime | None = None) -> EditionSource:
    now = clock or datetime(2026, 12, 4, 6, 0, tzinfo=UTC)
    state = {"now": now}
    src = EditionSource({"DR": DR_URL, "Nordjyske": NJ_URL}, 1440, 2880, clock=lambda: state["now"])
    src.state = state  # type: ignore[attr-defined]
    return src


def test_parse_keeps_title_link_outlet_published_only() -> None:
    items = parse_feed("Nordjyske", rss(NJ_ITEM).encode())
    assert len(items) == 1
    item = items[0]
    assert (item.outlet, item.title) == ("Nordjyske", "Havnen faar ny kaj")
    assert item.link == "https://nj.example/n/2?id=7"  # utm tracking dropped
    assert item.published == datetime(2026, 12, 4, 5, 2, 45, tzinfo=UTC)
    assert not hasattr(item, "description")


def test_parse_skips_items_without_title_or_http_link() -> None:
    bad = "<item><title></title><link>https://x/1</link></item><item><title>t</title><link>javascript:x</link></item>"
    assert parse_feed("DR", rss(bad, DR_ITEM).encode())[0].title == "Dronning aabner udstilling"
    assert len(parse_feed("DR", rss(bad, DR_ITEM).encode())) == 1


def test_parse_malformed_raises() -> None:
    with pytest.raises(FeedError):
        parse_feed("DR", b"<rss><channel><item>")
    with pytest.raises(FeedError):
        parse_feed("DR", b"<html></html>")


@respx.mock
async def test_fetch_stores_headlines_without_bodies() -> None:
    respx.get(DR_URL).mock(
        return_value=httpx.Response(200, text=rss(DR_ITEM), headers={"ETag": 'W/"a"'})
    )
    respx.get(NJ_URL).mock(return_value=httpx.Response(200, text=rss(NJ_ITEM)))
    src = make()
    records = await src.fetch()
    assert {r.external_id for r in records} == {"DR:dr-1", "Nordjyske:nj-1"}
    dr = next(r for r in records if r.payload["outlet"] == "DR")
    assert set(dr.payload) == {"outlet", "title", "link", "published"}
    assert dr.kind == "headline"
    assert src.partial_error is None
    assert respx.calls[0].request.headers["user-agent"] == "HomeServerBot/1.0 (personal hub)"


@respx.mock
async def test_second_run_sends_etag_and_handles_304() -> None:
    route = respx.get(DR_URL).mock(
        side_effect=[
            httpx.Response(200, text=rss(DR_ITEM), headers={"ETag": 'W/"a"'}),
            httpx.Response(304),
        ]
    )
    respx.get(NJ_URL).mock(return_value=httpx.Response(200, text=rss(NJ_ITEM)))
    src = make()
    await src.fetch()
    src.state["now"] += timedelta(hours=24)  # type: ignore[attr-defined]
    records = await src.fetch()
    assert route.calls[1].request.headers["if-none-match"] == 'W/"a"'
    assert all(r.payload["outlet"] != "DR" for r in records)


@respx.mock
async def test_one_request_per_feed_within_min_interval() -> None:
    route = respx.get(DR_URL).mock(return_value=httpx.Response(200, text=rss(DR_ITEM)))
    respx.get(NJ_URL).mock(return_value=httpx.Response(200, text=rss(NJ_ITEM)))
    src = make()
    await src.fetch()
    src.state["now"] += timedelta(hours=3)  # type: ignore[attr-defined]
    assert await src.fetch() == []
    assert route.call_count == 1


@respx.mock
async def test_failing_outlet_does_not_block_the_other() -> None:
    respx.get(DR_URL).mock(return_value=httpx.Response(500))
    respx.get(NJ_URL).mock(return_value=httpx.Response(200, text=rss(NJ_ITEM)))
    src = make()
    records = await src.fetch()
    assert [r.external_id for r in records] == ["Nordjyske:nj-1"]
    assert src.partial_error is not None and "DR" in src.partial_error


@respx.mock
async def test_malformed_feed_counts_as_failing_outlet() -> None:
    respx.get(DR_URL).mock(return_value=httpx.Response(200, text="<rss><channel>"))
    respx.get(NJ_URL).mock(return_value=httpx.Response(200, text=rss(NJ_ITEM)))
    src = make()
    assert len(await src.fetch()) == 1
    assert "not valid XML" in (src.partial_error or "")


@respx.mock
async def test_all_feeds_failing_fails_the_run() -> None:
    respx.get(DR_URL).mock(side_effect=httpx.ConnectError("x"))
    respx.get(NJ_URL).mock(return_value=httpx.Response(503))
    with pytest.raises(FeedError):
        await make().fetch()


def test_parse_refuses_entity_declarations() -> None:
    evil = b'<!DOCTYPE rss [<!ENTITY a "x">]><rss version="2.0"><channel/></rss>'
    with pytest.raises(FeedError):
        parse_feed("DR", evil)
