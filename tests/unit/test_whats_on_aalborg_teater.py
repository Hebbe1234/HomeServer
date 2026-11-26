from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.aalborg_teater import (
    LIST_URL,
    AalborgTeaterAdapter,
    AdapterError,
    parse_listing,
)

CPH = ZoneInfo("Europe/Copenhagen")
PAGE = (
    Path(__file__).parents[1] / "fixtures" / "whats_on" / "aalborg_teater_forestillinger.html"
).read_text("utf-8")
NOW = datetime(2030, 11, 26, 9, 0, tzinfo=CPH)


def test_each_production_becomes_a_theatre_event_spanning_its_run() -> None:
    events = parse_listing(PAGE, CPH, NOW)
    assert [e.title for e in events] == [
        "Example Drama",
        "Example Long Run & Friends",
        "Example One Night",
    ]
    first = events[0]
    assert first.kind == "theatre"
    assert first.venue == "Aalborg Teater"
    assert first.start == datetime(2030, 11, 19, 0, 0, tzinfo=CPH)
    assert first.end == datetime(2030, 12, 19, 23, 59, tzinfo=CPH)
    assert first.url == "https://aalborgteater.example/forestillinger/example-drama/"
    assert first.provider == "aalborg_teater"
    assert first.own_link is True


def test_year_on_both_ends_and_single_day_runs() -> None:
    long_run, one_night = parse_listing(PAGE, CPH, NOW)[1:]
    assert long_run.start == datetime(2030, 11, 27, 0, 0, tzinfo=CPH)
    assert long_run.end == datetime(2031, 6, 14, 23, 59, tzinfo=CPH)
    assert one_night.start == datetime(2031, 4, 3, 0, 0, tzinfo=CPH)
    assert one_night.end == datetime(2031, 4, 3, 23, 59, tzinfo=CPH)


def test_run_that_changes_year_without_a_year_on_the_first_date() -> None:
    page = PAGE.replace(
        "19. november \u2013 19. december 2030", "20. december \u2013 10. januar 2031"
    )
    first = parse_listing(page, CPH, NOW)[0]
    assert first.start == datetime(2030, 12, 20, 0, 0, tzinfo=CPH)
    assert first.end == datetime(2031, 1, 10, 23, 59, tzinfo=CPH)


def test_layout_change_raises_clear_error() -> None:
    with pytest.raises(AdapterError, match="aalborg teater"):
        parse_listing("<html><body>new layout</body></html>", CPH, NOW)


def test_unreadable_date_fails_the_page() -> None:
    bad = PAGE.replace("3. april 2031", "someday")
    with pytest.raises(AdapterError, match="aalborg teater"):
        parse_listing(bad, CPH, NOW)


@respx.mock
async def test_adapter_fetches_the_listing_once_a_day() -> None:
    respx.get(LIST_URL).mock(return_value=httpx.Response(200, text=PAGE))
    adapter = AalborgTeaterAdapter(CPH, now=lambda: NOW)
    assert adapter.min_interval_minutes == 1440
    async with httpx.AsyncClient() as client:
        assert len(await adapter.fetch(client)) == 3


@respx.mock
async def test_http_error_becomes_adapter_error() -> None:
    respx.get(LIST_URL).mock(return_value=httpx.Response(503))
    async with httpx.AsyncClient() as client:
        with pytest.raises(AdapterError, match="HTTP 503"):
            await AalborgTeaterAdapter(CPH, now=lambda: NOW).fetch(client)
