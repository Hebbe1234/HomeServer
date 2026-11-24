from datetime import date
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.sources.letterboxd.client import LetterboxdFetchError, fetch_diary

FIXTURE = Path(__file__).parent.parent / "fixtures" / "letterboxd" / "rss.xml"
URL = "https://letterboxd.com/sampleuser/rss/"


async def _fetch(text: str | None = None, status: int = 200) -> list:
    body = FIXTURE.read_text(encoding="utf-8") if text is None else text
    with respx.mock:
        respx.get(URL).respond(status, text=body)
        async with httpx.AsyncClient() as client:
            return await fetch_diary(client, "sampleuser")


async def test_parses_diary_entries_and_skips_lists() -> None:
    entries = await _fetch()

    assert [e.title for e in entries] == ["Focker In-Law", "All of a Sudden", "Klara and the Sun"]
    first = entries[0]
    assert first.guid == "letterboxd-review-1000001"
    assert first.year == 2026
    assert first.watched_date == date(2026, 11, 23)
    assert first.rating == 1.5
    assert first.rewatch is False
    assert first.tmdb_id == 1400336
    assert first.link == "https://letterboxd.com/sampleuser/film/focker-in-law/"
    assert first.review_text == "A short & sharp review. Second paragraph."


async def test_rewatch_and_watch_only_entry_has_no_review() -> None:
    second = (await _fetch())[1]
    assert second.rewatch is True
    assert second.rating == 4.0
    assert second.review_text is None


async def test_unrated_film() -> None:
    third = (await _fetch())[2]
    assert third.rating is None
    assert third.review_text is None


async def test_review_text_is_capped() -> None:
    long = "x" * 5000
    feed = FIXTURE.read_text(encoding="utf-8").replace("A short &amp; sharp review.", long)
    entries = await _fetch(feed)
    assert entries[0].review_text is not None
    assert len(entries[0].review_text) <= 1000


@pytest.mark.parametrize("status", [404, 500])
async def test_http_errors(status: int) -> None:
    with pytest.raises(LetterboxdFetchError, match=str(status)):
        await _fetch("", status)


async def test_malformed_xml() -> None:
    with pytest.raises(LetterboxdFetchError):
        await _fetch("<rss><channel>")


async def test_not_a_feed() -> None:
    with pytest.raises(LetterboxdFetchError):
        await _fetch("<html></html>")


async def test_doctype_rejected() -> None:
    evil = '<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss/>'
    with pytest.raises(LetterboxdFetchError, match="DOCTYPE"):
        await _fetch(evil)


async def test_network_error() -> None:
    with respx.mock:
        respx.get(URL).mock(side_effect=httpx.ConnectError("boom"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(LetterboxdFetchError):
                await fetch_diary(client, "sampleuser")


async def test_username_is_validated() -> None:
    async with httpx.AsyncClient() as client:
        with pytest.raises(LetterboxdFetchError):
            await fetch_diary(client, "../evil")
