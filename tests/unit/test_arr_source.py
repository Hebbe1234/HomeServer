import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.arr.client import (
    ArrFetchError,
    ArrService,
    fetch_calendar,
    fetch_health,
    fetch_inventory,
    fetch_queue,
)
from homeserver.sources.arr.source import ArrSource

FIX = Path(__file__).parent.parent / "fixtures" / "arr"
SONARR = ArrService("sonarr", "http://sonarr.test:8989", "secretkey")
RADARR = ArrService("radarr", "http://radarr.test:7878", "secretkey")
NOW = datetime(2026, 12, 4, 8, 0, tzinfo=UTC)


def _load(name: str) -> object:
    return json.loads((FIX / name).read_text())


def _mock(router: respx.MockRouter, svc: ArrService) -> None:
    router.get(f"{svc.url}/api/v3/calendar").respond(json=_load(f"{svc.kind}_calendar.json"))
    router.get(f"{svc.url}/api/v3/queue").respond(json=_load(f"{svc.kind}_queue.json"))
    router.get(f"{svc.url}/api/v3/health").respond(json=_load(f"{svc.kind}_health.json"))
    inv = "series" if svc.kind == "sonarr" else "movie"
    router.get(f"{svc.url}/api/v3/{inv}").respond(json=_load(f"{svc.kind}_{inv}.json"))


async def test_sonarr_calendar_parse_and_classify() -> None:
    with respx.mock(assert_all_called=False) as router:
        _mock(router, SONARR)
        async with httpx.AsyncClient() as client:
            items = await fetch_calendar(client, SONARR, date(2026, 11, 27), date(2026, 12, 18))
        req = router.calls[0].request
    assert req.headers["X-Api-Key"] == "secretkey"
    assert req.url.params["start"] == "2026-11-27" and req.url.params["end"] == "2026-12-18"
    by_id = {i.item_id: i for i in items}
    assert by_id[101].state == "arrived" and by_id[102].state == "upcoming"
    assert by_id[101].title == "Show A" and by_id[101].subtitle == "S01E01 Pilot"
    assert by_id[101].release == datetime(2026, 12, 3, 20, 0, tzinfo=UTC)
    assert by_id[103].release is None


async def test_radarr_calendar_parse_and_classify() -> None:
    with respx.mock(assert_all_called=False) as router:
        _mock(router, RADARR)
        async with httpx.AsyncClient() as client:
            items = await fetch_calendar(client, RADARR, date(2026, 11, 27), date(2026, 12, 18))
    by_id = {i.item_id: i for i in items}
    assert by_id[201].state == "arrived" and by_id[202].state == "upcoming"
    assert by_id[201].title == "Film One" and by_id[201].subtitle == "2026"
    assert by_id[201].release == datetime(2026, 12, 2, tzinfo=UTC)  # digital before cinema
    assert by_id[202].release == datetime(2026, 12, 12, tzinfo=UTC)
    assert by_id[201].tmdb_id == 5551 and by_id[201].year == 2026
    assert by_id[201].file_added == datetime(2026, 12, 3, 22, 0, tzinfo=UTC)
    assert by_id[202].file_added is None


async def test_sonarr_episode_file_added() -> None:
    with respx.mock(assert_all_called=False) as router:
        _mock(router, SONARR)
        async with httpx.AsyncClient() as client:
            items = await fetch_calendar(client, SONARR, date(2026, 11, 27), date(2026, 12, 18))
        req = router.calls[0].request
    assert req.url.params["includeEpisodeFile"] == "true"
    assert {i.item_id: i.file_added for i in items}[101] == datetime(2026, 12, 4, 1, tzinfo=UTC)


async def test_queue_and_health() -> None:
    with respx.mock(assert_all_called=False) as router:
        _mock(router, SONARR)
        async with httpx.AsyncClient() as client:
            queue = await fetch_queue(client, SONARR)
            health = await fetch_health(client, SONARR)
    assert [(q.title, q.status, q.progress) for q in queue] == [
        ("Show.A.S01E02.1080p", "downloading", 0.75)
    ]
    assert [(h.level, h.message) for h in health] == [
        ("warning", "Indexers unavailable due to failures")
    ]


async def test_http_error_has_no_key() -> None:
    with respx.mock() as router:
        router.get(f"{SONARR.url}/api/v3/health").respond(401)
        async with httpx.AsyncClient() as client:
            with pytest.raises(ArrFetchError) as exc:
                await fetch_health(client, SONARR)
    assert "401" in str(exc.value) and "secretkey" not in str(exc.value)


async def test_source_records() -> None:
    with respx.mock() as router:
        _mock(router, SONARR)
        _mock(router, RADARR)
        source = ArrSource([SONARR, RADARR], 30, 120, now=lambda: NOW)
        records = await source.fetch()
        again = await source.fetch()
    ids = sorted((r.kind, r.external_id) for r in records)
    # inventory is daily: the second run (same instant) leaves it out, the rest is identical
    assert [i for i in ids if i[0] != "inventory"] == sorted((r.kind, r.external_id) for r in again)
    assert any(k == "inventory" for k, _ in ids)
    assert ("calendar", "sonarr:101") in ids and ("calendar", "radarr:202") in ids
    assert ("queue", "sonarr") in ids and ("health", "radarr") in ids
    assert source.partial_error is None
    cal = next(r for r in records if r.external_id == "sonarr:102")
    assert cal.payload == {
        "service": "sonarr",
        "title": "Show A",
        "subtitle": "S01E02 Second",
        "release": "2026-12-10T20:00:00+00:00",
        "state": "upcoming",
        "year": None,
        "tmdb_id": None,
        "file_added": None,
    }
    assert cal.observed_at == datetime(2026, 12, 10, 20, tzinfo=UTC)
    health = next(r for r in records if r.kind == "health" and r.external_id == "sonarr")
    assert health.payload["state"] == "warning"
    assert health.payload["issues"][0]["message"] == "Indexers unavailable due to failures"
    queue = next(r for r in records if r.kind == "queue" and r.external_id == "sonarr")
    assert queue.payload["items"][0]["progress"] == 0.75


async def test_radarr_inventory() -> None:
    with respx.mock(assert_all_called=False) as router:
        _mock(router, RADARR)
        async with httpx.AsyncClient() as client:
            items = await fetch_inventory(client, RADARR)
    one, two = items
    assert one.size_bytes == 4294967296 and one.tags == (1, 3)
    assert one.tmdb_id == 5551 and one.imdb_id == "tt0000201"
    assert one.added == datetime(2026, 11, 1, 10, tzinfo=UTC)
    assert two.size_bytes == 0 and two.imdb_id is None


async def test_sonarr_inventory_uses_statistics() -> None:
    with respx.mock(assert_all_called=False) as router:
        _mock(router, SONARR)
        async with httpx.AsyncClient() as client:
            items = await fetch_inventory(client, SONARR)
    a, b = items
    assert a.size_bytes == 1073741824 and a.tvdb_id == 9001 and a.tags == (2,)
    assert b.size_bytes == 0 and b.added is None


async def test_source_inventory_records_daily() -> None:
    clock = [NOW]
    with respx.mock() as router:
        _mock(router, SONARR)
        _mock(router, RADARR)
        source = ArrSource([SONARR, RADARR], 30, 120, now=lambda: clock[0])
        first = await source.fetch()
        clock[0] = NOW + timedelta(minutes=30)
        second = await source.fetch()
        clock[0] = NOW + timedelta(hours=24)
        third = await source.fetch()
    inv = {r.external_id: r for r in first if r.kind == "inventory"}
    assert set(inv) == {"radarr:201", "radarr:202", "sonarr:11", "sonarr:12"}
    assert inv["radarr:201"].payload == {
        "service": "radarr",
        "title": "Film One",
        "size_bytes": 4294967296,
        "added": "2026-11-01T10:00:00+00:00",
        "tags": [1, 3],
        "tmdb_id": 5551,
        "imdb_id": "tt0000201",
        "tvdb_id": None,
    }
    assert not any(r.kind == "inventory" for r in second)
    assert sum(r.kind == "inventory" for r in third) == 4
    assert not any("path" in r.payload for r in first if r.kind == "inventory")


async def test_unreachable_service_is_degraded_not_an_exception() -> None:
    with respx.mock() as router:
        _mock(router, RADARR)
        router.route(host="sonarr.test").mock(side_effect=httpx.ConnectError("boom"))
        source = ArrSource([SONARR, RADARR], 30, 120, now=lambda: NOW)
        records = await source.fetch()
    assert source.partial_error is not None and "sonarr" in source.partial_error
    assert "secretkey" not in source.partial_error
    health = next(r for r in records if r.kind == "health" and r.external_id == "sonarr")
    assert health.payload["state"] == "unreachable"
    assert any(r.external_id == "radarr:201" for r in records)
    assert not any(r.external_id.startswith("sonarr:") and r.kind == "calendar" for r in records)


async def test_unconfigured_is_a_status_not_a_failure() -> None:
    source = ArrSource([], 30, 120, now=lambda: NOW)
    assert await source.fetch() == []
    assert source.partial_error == "unconfigured"


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def _arr(settings: Settings) -> ArrSource:
    (src,) = [s for s in default_registry(settings).all() if s.name == "arr"]
    assert isinstance(src, ArrSource)
    return src


def test_registered_always_and_unconfigured_without_keys() -> None:
    assert _arr(_settings())._services == []
    assert _arr(_settings(sonarr_url="", sonarr_api_key=""))._services == []
    assert _arr(_settings(sonarr_url=SONARR.url))._services == []  # key missing


def test_registered_with_services_and_defaults() -> None:
    s = _settings(
        sonarr_url=SONARR.url, sonarr_api_key="k", radarr_url=RADARR.url, radarr_api_key="k"
    )
    src = _arr(s)
    assert [x.kind for x in src._services] == ["sonarr", "radarr"]
    assert (s.arr_interval_minutes, s.arr_max_age_minutes) == (30, 120)
