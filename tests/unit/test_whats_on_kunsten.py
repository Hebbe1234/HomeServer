from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.kunsten import (
    CALENDAR_URL,
    EXHIBITIONS_URL,
    AdapterError,
    KunstenAdapter,
    parse_calendar,
    parse_exhibitions,
)

CPH = ZoneInfo("Europe/Copenhagen")
FIX = Path(__file__).parents[1] / "fixtures" / "whats_on"
CAL = (FIX / "kunsten_calendar.html").read_text("utf-8")
EXH = (FIX / "kunsten_exhibitions.html").read_text("utf-8")
NOW = datetime(2030, 11, 26, 9, 0, tzinfo=CPH)


def test_calendar_gives_one_event_per_row_with_start_and_end() -> None:
    events = parse_calendar(CAL, CPH)
    assert len(events) == 3
    first = events[0]
    assert first.kind == "other"
    assert first.title == "Example Talk & Tea"
    assert first.venue == "Kunsten"
    assert first.start == datetime(2030, 12, 3, 18, 45, tzinfo=CPH)
    assert first.end == datetime(2030, 12, 3, 20, 45, tzinfo=CPH)
    assert first.url == "https://www.kunsten.dk/example-talk-1"
    assert first.provider == "kunsten"
    assert first.own_link is True
    assert events[1].start == datetime(2031, 1, 14, 17, 0, tzinfo=CPH)


def test_exhibitions_use_date_range_and_skip_ended_and_open_ended() -> None:
    events = parse_exhibitions(EXH, CPH, NOW)
    titles = [e.title for e in events]
    assert titles == ["Example Show: Blue", "Example Far Show"]
    blue = events[0]
    assert blue.kind == "exhibition"
    assert blue.start == datetime(2030, 10, 8, 0, 0, tzinfo=CPH)
    assert blue.end == datetime(2031, 5, 9, 23, 59, tzinfo=CPH)
    assert blue.url == "https://www.kunsten.dk/example-show-blue-10"


def test_layout_change_raises_clear_error_and_writes_nothing() -> None:
    with pytest.raises(AdapterError, match="kunsten calendar"):
        parse_calendar("<html><body>new layout</body></html>", CPH)
    with pytest.raises(AdapterError, match="kunsten exhibitions"):
        parse_exhibitions("<html></html>", CPH, NOW)


def test_row_with_bad_date_fails_the_whole_page() -> None:
    bad = CAL.replace("3. dec 2030", "someday")
    with pytest.raises(AdapterError, match="kunsten calendar"):
        parse_calendar(bad, CPH)


@pytest.mark.asyncio
@respx.mock
async def test_fetch_requests_each_page_once() -> None:
    cal = respx.get(CALENDAR_URL).mock(return_value=httpx.Response(200, text=CAL))
    exh = respx.get(EXHIBITIONS_URL).mock(return_value=httpx.Response(200, text=EXH))
    async with httpx.AsyncClient() as client:
        events = await KunstenAdapter(CPH, now=lambda: NOW).fetch(client)
    assert cal.call_count == exh.call_count == 1
    assert len(events) == 5
    assert KunstenAdapter(CPH).min_interval_minutes == 1440


@pytest.mark.asyncio
@respx.mock
async def test_http_error_is_secret_free_adapter_error() -> None:
    respx.get(CALENDAR_URL).mock(return_value=httpx.Response(503))
    async with httpx.AsyncClient() as client:
        with pytest.raises(AdapterError, match="HTTP 503"):
            await KunstenAdapter(CPH, now=lambda: NOW).fetch(client)
