from datetime import UTC, date, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi import FastAPI

from homeserver.api.podcast import router
from homeserver.core.config import Settings
from homeserver.podcast import Episode, build_feed, list_episodes, todays_audio_url
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 30, 8, 0, tzinfo=UTC)
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def make_app(tmp_path: Path) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.state.settings = Settings(
        database_url="postgresql://x/y",
        home_lat=55.0,
        home_lon=12.0,
        spoken_brief_dir=str(tmp_path),
    )
    app.state.clock = FixedClock(NOW)
    return app


def client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://hub:8000")


def test_list_episodes_newest_first_and_ignores_other_files(tmp_path: Path) -> None:
    (tmp_path / "2026-11-28.mp3").write_bytes(b"a")
    (tmp_path / "2026-11-30.mp3").write_bytes(b"abc")
    (tmp_path / ".2026-11-30.mp3.tmp").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("x")
    assert list_episodes(tmp_path) == [
        Episode(date(2026, 11, 30), 3),
        Episode(date(2026, 11, 28), 1),
    ]
    assert list_episodes(tmp_path / "missing") == []


def test_feed_is_well_formed_rss_with_enclosures_and_tokens() -> None:
    xml = build_feed(
        [Episode(date(2026, 11, 30), 1234), Episode(date(2026, 11, 29), 99)],
        base_url="http://hub:8000/",
        token="hs_a&b",  # noqa: S106
        built_at=NOW,
    )
    root = ET.fromstring(  # noqa: S314
        xml
    )
    assert root.tag == "rss" and root.get("version") == "2.0"
    channel = root.find("channel")
    assert channel is not None
    assert channel.findtext("title") and channel.findtext(f"{ITUNES}explicit") == "false"
    items = channel.findall("item")
    assert len(items) == 2
    enc = items[0].find("enclosure")
    assert enc is not None
    assert enc.get("url") == "http://hub:8000/brief/audio/2026-11-30.mp3?token=hs_a%26b"
    assert enc.get("length") == "1234" and enc.get("type") == "audio/mpeg"
    assert items[0].findtext("guid") == "brief-2026-11-30@homeserver"
    assert items[0].findtext("pubDate") == "Mon, 30 Nov 2026 06:30:00 +0000"


async def test_feed_route_lists_stored_files_with_the_request_token(tmp_path: Path) -> None:
    (tmp_path / "2026-11-30.mp3").write_bytes(b"abc")
    async with client(make_app(tmp_path)) as c:
        r = await c.get("/brief/feed.xml", params={"token": "hs_tok"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/rss+xml")
    enc = ET.fromstring(  # noqa: S314
        r.text
    ).find("channel/item/enclosure")
    assert enc is not None
    assert enc.get("url") == "http://hub:8000/brief/audio/2026-11-30.mp3?token=hs_tok"


async def test_feed_with_no_files_is_an_empty_valid_feed(tmp_path: Path) -> None:
    async with client(make_app(tmp_path)) as c:
        r = await c.get("/brief/feed.xml")
    assert r.status_code == 200
    assert (
        ET.fromstring(  # noqa: S314
            r.text
        ).findall("channel/item")
        == []
    )


async def test_audio_serves_the_file_and_ranges(tmp_path: Path) -> None:
    (tmp_path / "2026-11-30.mp3").write_bytes(bytes(range(100)))
    async with client(make_app(tmp_path)) as c:
        full = await c.get("/brief/audio/2026-11-30.mp3")
        part = await c.get("/brief/audio/2026-11-30.mp3", headers={"Range": "bytes=10-19"})
    assert full.status_code == 200 and full.headers["content-type"] == "audio/mpeg"
    assert full.headers["accept-ranges"] == "bytes" and len(full.content) == 100
    assert part.status_code == 206
    assert part.content == bytes(range(10, 20))
    assert part.headers["content-range"] == "bytes 10-19/100"


@pytest.mark.parametrize("day", ["2026-11-29", "2026-13-40", "..%2Fsecret", "x"])
async def test_audio_unknown_or_malformed_day_is_404(tmp_path: Path, day: str) -> None:
    (tmp_path / "secret.mp3").write_bytes(b"s")
    async with client(make_app(tmp_path)) as c:
        r = await c.get(f"/brief/audio/{day}.mp3")
    assert r.status_code == 404


def test_todays_audio_url_only_when_the_file_exists(tmp_path: Path) -> None:
    today = date(2026, 11, 30)
    assert todays_audio_url(tmp_path, today) is None
    (tmp_path / "2026-11-29.mp3").write_bytes(b"y")
    assert todays_audio_url(tmp_path, today) is None
    (tmp_path / "2026-11-30.mp3").write_bytes(b"t")
    assert todays_audio_url(tmp_path, today) == "/brief/audio/2026-11-30.mp3"
