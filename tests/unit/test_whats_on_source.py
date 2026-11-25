import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.base import Record
from homeserver.sources.whats_on.event import Event, dedupe, dedupe_key
from homeserver.sources.whats_on.skraaen import (
    FEED_URL,
    AdapterError,
    SkraaenAdapter,
    parse_feed,
)
from homeserver.sources.whats_on.source import WhatsOnSource

CPH = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
FEED = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "whats_on" / "skraaen_event_feed.json").read_text()
)


def ev(title: str = "Example Band", venue: str = "Skraaen", hour: int = 20, **kw: object) -> Event:
    return Event(
        kind=str(kw.pop("kind", "concert")),
        title=title,
        venue=venue,
        start=datetime(2030, 1, 10, hour, 0, tzinfo=CPH),
        **kw,  # type: ignore[arg-type]
    )


def test_parse_skraaen_fixture() -> None:
    events = parse_feed(FEED, CPH)
    assert [e.title for e in events] == ["Example Band", "Another Artist (US)"]
    first = events[0]
    assert first.kind == "concert"
    assert first.venue == "Skraaen"
    assert first.start == datetime(2030, 1, 10, 20, 0, tzinfo=CPH)
    assert first.url == "https://tickets.example/event/1001/"
    assert first.price == 280.0
    assert events[1].price is None


def test_parse_skips_bad_rows_and_rejects_non_list() -> None:
    rows = [
        {"event_title": "", "start": "2030-01-10 20:00:00"},
        {"event_title": "x", "start": "bad"},
        3,
    ]
    assert parse_feed(rows, CPH) == []
    with pytest.raises(AdapterError):
        parse_feed({"a": 1}, CPH)


async def test_skraaen_adapter_follows_redirect_and_maps_http_errors() -> None:
    with respx.mock:
        respx.get(FEED_URL).mock(
            return_value=httpx.Response(301, headers={"location": "https://www.skraaen.dk/feed"})
        )
        respx.get("https://www.skraaen.dk/feed").mock(return_value=httpx.Response(200, json=FEED))
        async with httpx.AsyncClient() as client:
            assert len(await SkraaenAdapter(CPH).fetch(client)) == 2
    with respx.mock:
        respx.get(FEED_URL).mock(return_value=httpx.Response(500))
        async with httpx.AsyncClient() as client:
            with pytest.raises(AdapterError, match="HTTP 500"):
                await SkraaenAdapter(CPH).fetch(client)


def test_event_validates_kind_and_timezone() -> None:
    with pytest.raises(ValueError):
        ev(kind="party")
    with pytest.raises(ValueError):
        Event(kind="film", title="t", venue="v", start=datetime(2030, 1, 1, 20, 0))


def test_dedupe_same_event_from_two_providers_appears_once_with_venue_link() -> None:
    listing = ev(
        "EXAMPLE  band", provider="listing", own_link=False, url="https://listing.example/1"
    )
    own = ev("Example Band", provider="skraaen", own_link=True, url="https://venue.example/1")
    for order in ([listing, own], [own, listing]):
        result = dedupe(order)
        assert len(result) == 1
        assert result[0].url == "https://venue.example/1"


def test_dedupe_keeps_different_start_or_venue_and_ignores_diacritics() -> None:
    assert len(dedupe([ev(hour=19), ev(hour=21), ev(venue="Other")])) == 3
    assert dedupe_key(ev("Café Ørsted")) == dedupe_key(ev("cafe orsted"))
    assert dedupe_key(ev(venue="Skraaen")) == dedupe_key(ev(venue="skraaen "))


class FakeAdapter:
    def __init__(self, name: str, events: list[Event] | None = None) -> None:
        self.name = name
        self._events = events
        self.calls = 0

    async def fetch(self, client: httpx.AsyncClient) -> list[Event]:
        self.calls += 1
        if self._events is None:
            raise AdapterError(f"{self.name} down")
        return self._events


def _source(*adapters: FakeAdapter) -> WhatsOnSource:
    return WhatsOnSource(list(adapters), 360, 1440, now=lambda: NOW)


async def test_source_stores_deduped_event_records() -> None:
    dup = ev(provider="listing", own_link=False)
    src = _source(
        FakeAdapter("a", [ev(url="https://v.example/1"), ev("Other")]), FakeAdapter("b", [dup])
    )
    records: list[Record] = await src.fetch()
    assert len(records) == 2
    r = next(r for r in records if r.payload["title"] == "Example Band")
    assert (r.source, r.kind, r.observed_at) == ("whats_on", "event", NOW)
    assert r.external_id == dedupe_key(ev())
    assert r.payload["start"] == "2030-01-10T20:00:00+01:00"
    assert r.payload["venue"] == "Skraaen"
    assert src.partial_error is None


async def test_failing_adapter_does_not_stop_others_and_is_reported() -> None:
    src = _source(FakeAdapter("bad"), FakeAdapter("good", [ev()]))
    records = await src.fetch()
    assert len(records) == 1
    assert src.partial_error is not None and "bad down" in src.partial_error


async def test_all_adapters_failing_fails_the_run() -> None:
    with pytest.raises(RuntimeError, match="bad down"):
        await _source(FakeAdapter("bad")).fetch()


class Clock:
    def __init__(self) -> None:
        self.t = NOW

    def __call__(self) -> datetime:
        return self.t


async def test_scraper_runs_once_a_day_but_fast_adapter_every_six_hours() -> None:
    clock = Clock()
    slow, fast = FakeAdapter("slow", [ev("Slow")]), FakeAdapter("fast", [ev("Fast")])
    fast.min_interval_minutes = 360  # type: ignore[attr-defined]
    src = WhatsOnSource([slow, fast], 360, 1440, now=clock)
    assert len(await src.fetch()) == 2  # both due
    clock.t = NOW + timedelta(hours=6)
    records = await src.fetch()
    assert (slow.calls, fast.calls) == (1, 2)  # slow not due: skipped, not an error
    assert [r.payload["title"] for r in records] == ["Fast"]
    assert src.partial_error is None
    clock.t = NOW + timedelta(hours=24)
    await src.fetch()
    assert (slow.calls, fast.calls) == (2, 3)


async def test_restart_uses_stored_observed_at() -> None:
    adapter = FakeAdapter("a", [ev()])
    stored = {"a": NOW - timedelta(hours=2)}
    src = WhatsOnSource([adapter], 360, 1440, now=lambda: NOW, last_runs=lambda: stored)
    assert await src.fetch() == []
    assert adapter.calls == 0
    old = WhatsOnSource(
        [adapter], 360, 1440, now=lambda: NOW, last_runs=lambda: {"a": NOW - timedelta(hours=25)}
    )
    assert len(await old.fetch()) == 1


async def test_failing_adapter_retried_but_not_more_than_hourly() -> None:
    clock = Clock()
    flaky = FakeAdapter("flaky")
    good = FakeAdapter("good", [ev()])
    good.min_interval_minutes = 1  # type: ignore[attr-defined]
    src = WhatsOnSource([flaky, good], 360, 1440, now=clock)
    await src.fetch()
    assert flaky.calls == 1 and src.partial_error is not None
    clock.t = NOW + timedelta(minutes=30)
    await src.fetch()
    assert flaky.calls == 1  # too soon to retry
    assert src.partial_error is not None and "flaky down" in src.partial_error
    clock.t = NOW + timedelta(minutes=61)
    await src.fetch()
    assert flaky.calls == 2
    flaky._events = [ev("Back")]
    clock.t = NOW + timedelta(minutes=125)
    await src.fetch()
    assert flaky.calls == 3 and src.partial_error is None


def test_skraaen_keeps_six_hour_interval() -> None:
    assert SkraaenAdapter(CPH).min_interval_minutes == 360


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def test_registered_by_default_and_can_be_disabled() -> None:
    names = [s.name for s in default_registry(_settings()).all()]
    assert "whats_on" in names
    off = default_registry(_settings(whats_on_enabled=False))
    assert "whats_on" not in [s.name for s in off.all()]
