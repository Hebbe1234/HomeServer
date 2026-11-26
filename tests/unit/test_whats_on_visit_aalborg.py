from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.visit_aalborg import (
    EVENTS_URL,
    AdapterError,
    VisitAalborgAdapter,
    parse_events,
)

CPH = ZoneInfo("Europe/Copenhagen")
PAGE = (
    Path(__file__).parents[1] / "fixtures" / "whats_on" / "visit_aalborg_events.html"
).read_text("utf-8")
NOW = datetime(2030, 11, 26, 9, 0, tzinfo=CPH)


def test_only_current_aalborg_events_are_kept() -> None:
    events = parse_events(PAGE, CPH, NOW)
    assert [e.title for e in events] == [
        "Example Show \u2013 Part One",
        "Example Fair & Market",
        "Example No Place",  # no location line: kept, only a named other town is dropped
    ]
    first = events[0]
    assert first.kind == "other"
    assert first.venue == "Visit Aalborg"
    assert first.start == datetime(2030, 6, 24, 0, 0, tzinfo=CPH)
    assert first.end == datetime(2031, 1, 3, 23, 59, tzinfo=CPH)
    assert first.url == "https://visit.example/nordjylland/planlaeg-din-tur/example-show-gdk1"
    assert first.provider == "visit_aalborg"
    assert first.own_link is False  # an aggregator: the venue's own page wins when deduping


def test_single_day_event() -> None:
    fair = parse_events(PAGE, CPH, NOW)[1]
    assert fair.start == datetime(2030, 12, 6, 0, 0, tzinfo=CPH)
    assert fair.end == datetime(2030, 12, 6, 23, 59, tzinfo=CPH)


def test_layout_change_raises_clear_error() -> None:
    with pytest.raises(AdapterError, match="visit aalborg"):
        parse_events("<html><body>new layout</body></html>", CPH, NOW)


def test_unreadable_date_fails_the_page() -> None:
    with pytest.raises(AdapterError, match="visit aalborg"):
        parse_events(PAGE.replace("06.12.2030", "soon"), CPH, NOW)


@respx.mock
async def test_adapter_fetches_the_html_page_once_a_day_and_never_the_api() -> None:
    route = respx.get(EVENTS_URL).mock(return_value=httpx.Response(200, text=PAGE))
    adapter = VisitAalborgAdapter(CPH, now=lambda: NOW)
    assert adapter.min_interval_minutes == 1440
    assert "/api/" not in EVENTS_URL  # robots.txt disallows /api/*
    async with httpx.AsyncClient() as client:
        assert len(await adapter.fetch(client)) == 3
    assert route.call_count == 1


@respx.mock
async def test_http_error_becomes_adapter_error() -> None:
    respx.get(EVENTS_URL).mock(return_value=httpx.Response(500))
    async with httpx.AsyncClient() as client:
        with pytest.raises(AdapterError, match="HTTP 500"):
            await VisitAalborgAdapter(CPH, now=lambda: NOW).fetch(client)
