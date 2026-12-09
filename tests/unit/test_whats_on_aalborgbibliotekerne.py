from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.sources.whats_on.aalborgbibliotekerne import (
    PAGE_URL,
    AalborgBibliotekerneAdapter,
    parse_page,
)
from homeserver.sources.whats_on.drift import RunStats, detect_drift, run_stats
from homeserver.sources.whats_on.skraaen import AdapterError

TZ = ZoneInfo("Europe/Copenhagen")
DIR = Path(__file__).parent.parent / "fixtures" / "whats_on"


def _p0() -> str:
    return (DIR / "aalborgbibliotekerne_p0.html").read_text("utf-8")


def _p1() -> str:
    return (DIR / "aalborgbibliotekerne_p1.html").read_text("utf-8")


def test_parse_keeps_all_cards_when_children_included() -> None:
    assert len(parse_page(_p0(), TZ, exclude_children=False)) == 25


def test_parse_maps_fields() -> None:
    events = parse_page(_p0(), TZ, exclude_children=False)
    first = events[0]
    assert first.title == "Vi julehygger med dig på Nibe Bibliotek"
    assert first.venue == "Nibe Bibliotek" and first.provider == "aalborgbibliotekerne"
    assert first.kind == "library"
    assert first.start.isoformat() == "2026-12-01T10:00:00+01:00"
    assert first.end is not None and first.end.isoformat() == "2026-12-23T15:00:00+01:00"
    assert first.url == (
        "https://www.aalborgbibliotekerne.dk/nibe-bibliotek/arrangementer/born/"
        "vi-julehygger-med-dig-pa-nibe-bibliotek"
    )
    assert first.extra == {"branch": "Nibe Bibliotek", "audience": "children", "free": True}
    assert first.price is None


def test_parse_paid_adult_event() -> None:
    events = parse_page(_p0(), TZ, exclude_children=False)
    paid = next(e for e in events if e.title.startswith("Mens vi venter på jul"))
    assert paid.extra["audience"] == "adults" and paid.extra["free"] is False
    assert paid.price == 30.0
    assert paid.venue == "Hovedbiblioteket i Aalborg"


def test_price_range_uses_lowest() -> None:
    events = parse_page(_p0(), TZ, exclude_children=False)
    puzzle = next(e for e in events if "puslespil" in (e.url or ""))
    assert puzzle.price == 75.0


def test_audience_falls_back_to_url_when_tag_missing() -> None:
    events = parse_page(_p0(), TZ, exclude_children=False)
    untagged = [e for e in events if e.start.isoformat().startswith("2026-12-11T10:15")]
    assert untagged and untagged[0].extra["audience"] == "children"
    assert untagged[0].extra["free"] is False


def test_children_dropped_by_default() -> None:
    events = parse_page(_p0(), TZ)
    assert events and all(e.extra["audience"] != "children" for e in events)
    assert len(events) == 8


def test_branch_filter() -> None:
    events = parse_page(_p0(), TZ, exclude_children=False, branches=["hasseris"])
    assert [e.extra["branch"] for e in events] == ["Hasseris Bibliotek"]


def test_layout_change_raises_clear_error() -> None:
    with pytest.raises(AdapterError, match="aalborgbibliotekerne"):
        parse_page("<html>nothing</html>", TZ)


def test_unreadable_card_raises() -> None:
    broken = _p0().replace("2026-12-01T10:00:00+01:00/", "soon/")
    with pytest.raises(AdapterError, match="aalborgbibliotekerne"):
        parse_page(broken, TZ)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_follows_pager_once_and_dedupes() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=_p1() if request.url.params.get("page") else _p0())

    route = respx.get(PAGE_URL).mock(side_effect=answer)
    async with httpx.AsyncClient() as client:
        adapter = AalborgBibliotekerneAdapter(TZ, exclude_children=False, pause_seconds=0)
        events = await adapter.fetch(client)
    assert route.call_count == 2
    assert len(events) == 39  # page 1 repeats page 0 and adds the rest


@pytest.mark.asyncio
@respx.mock
async def test_adapter_maps_errors() -> None:
    route = respx.get(PAGE_URL)
    async with httpx.AsyncClient() as client:
        route.mock(return_value=httpx.Response(403))
        with pytest.raises(AdapterError, match="HTTP 403"):
            await AalborgBibliotekerneAdapter(TZ).fetch(client)
        route.mock(side_effect=httpx.ConnectError("secret-host"))
        with pytest.raises(AdapterError) as exc:
            await AalborgBibliotekerneAdapter(TZ).fetch(client)
        assert "secret" not in str(exc.value)


def test_adapter_runs_at_most_daily() -> None:
    assert AalborgBibliotekerneAdapter(TZ).min_interval_minutes == 1440


def test_drift_sentinel_accepts_fixture_and_flags_collapse() -> None:
    now = datetime(2026, 12, 9, 12, 0, tzinfo=TZ)
    events = parse_page(_p0(), TZ, exclude_children=False)
    current = run_stats(events, now)
    assert current.count == 25 and current.valid_share == 1.0
    usual = [RunStats(25, 1.0, 20.0)] * 6
    assert detect_drift("aalborgbibliotekerne", current, usual) is None
    collapsed = run_stats(events[:3], now)
    message = detect_drift("aalborgbibliotekerne", collapsed, usual)
    assert message == "aalborgbibliotekerne: 3 events (usually 25)"


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def test_settings_defaults_and_branch_list() -> None:
    assert _settings().library_exclude_children is True
    assert _settings().library_branch_list == []
    assert _settings(library_branches=" Hasseris , Nibe ,").library_branch_list == [
        "Hasseris",
        "Nibe",
    ]
