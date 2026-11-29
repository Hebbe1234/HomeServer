from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import delete
from sqlalchemy.orm import Session

from homeserver.api.network import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import list_network_devices, network_summary, new_unknown_devices_since
from homeserver.sources.base import Record
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
PHONE = "02:00:00:00:00:02"
DESK = "02:00:00:00:00:01"
STRANGER = "02:00:00:00:00:09"
OLD = "02:00:00:00:00:07"


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def device(
    session: Session, mac: str, ip: str, online: bool, seen_min_ago: int, first_days_ago: int = 5
) -> None:
    Repository(session).upsert_record(
        Record(
            "network",
            "device",
            mac,
            {
                "mac": mac,
                "ip": ip,
                "hostname": f"host-{ip[-2:]}",
                "dhcp": True,
                "vendor": None,
                "online": online,
                "first_seen": (NOW - timedelta(days=first_days_ago)).isoformat(),
                "last_seen": (NOW - timedelta(minutes=seen_min_ago)).isoformat(),
            },
            NOW,
        )
    )


def seed(session: Session) -> None:
    device(session, PHONE, "192.0.2.21", True, 1)
    device(session, DESK, "192.0.2.10", True, 1)
    device(session, STRANGER, "192.0.2.99", True, 1, first_days_ago=0)
    device(session, OLD, "192.0.2.50", False, 600)
    repo = Repository(session)
    repo.set_device_label(PHONE, "Alex phone", True, NOW)
    repo.set_device_label(DESK, "Desktop", True, NOW)
    session.flush()


async def call(app: FastAPI, method: str, url: str, **kw: Any) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)


def test_devices_sorted_unknown_first_then_online(session: Session) -> None:
    seed(session)
    devices = list_network_devices(Repository(session))
    assert [d.mac for d in devices][:2] == [STRANGER, OLD]  # unknown: online one first
    assert {d.mac for d in devices if d.known} == {PHONE, DESK}


def test_summary_counts_names_and_presence_window(session: Session) -> None:
    seed(session)
    repo = Repository(session)
    repo.set_device_label(OLD, "Old laptop", True, NOW)  # known, offline for 10 hours
    summary = network_summary(list_network_devices(repo), NOW)
    assert (summary.online, summary.unknown_online) == (3, 1)
    assert summary.known_online_names == ["Alex phone", "Desktop"]
    assert summary.who_is_home == ["Alex phone", "Desktop"]  # not the 10 h old one

    later = network_summary(list_network_devices(repo), NOW + timedelta(minutes=20))
    assert later.who_is_home == []  # nothing seen in the last 15 minutes any more


def test_new_unknown_devices_since(session: Session) -> None:
    seed(session)
    repo = Repository(session)
    assert [d.mac for d in new_unknown_devices_since(repo, NOW - timedelta(hours=1))] == [STRANGER]
    assert new_unknown_devices_since(repo, NOW + timedelta(hours=1)) == []


async def test_rest_lists_everything(app: FastAPI, session: Session) -> None:
    seed(session)
    body = (await call(app, "GET", "/network/devices")).json()
    assert body["online"] == 3 and body["unknown_online"] == 1
    assert body["who_is_home"] == ["Alex phone", "Desktop"]
    first = body["devices"][0]
    assert first["mac"] == STRANGER and first["known"] is False and first["name"] is None
    assert first["ip"] == "192.0.2.99" and "first_seen" in first and "last_seen" in first


async def test_patch_sets_name_and_known_and_keeps_the_other(
    app: FastAPI, session: Session
) -> None:
    seed(session)
    r = await call(app, "PATCH", f"/network/devices/{STRANGER.upper()}", json={"name": "Printer"})
    assert r.status_code == 200
    assert r.json()["name"] == "Printer" and r.json()["known"] is False

    r = await call(app, "PATCH", f"/network/devices/{STRANGER}", json={"known": True})
    assert r.json()["name"] == "Printer" and r.json()["known"] is True

    r = await call(app, "PATCH", f"/network/devices/{STRANGER}", json={"name": None})
    assert r.json()["name"] is None and r.json()["known"] is True


async def test_patch_unknown_mac_is_404_and_bad_body_422(app: FastAPI, session: Session) -> None:
    seed(session)
    assert (
        await call(app, "PATCH", "/network/devices/02:00:00:00:00:ff", json={"known": True})
    ).status_code == 404
    long_name = {"name": "x" * 101}
    assert (await call(app, "PATCH", f"/network/devices/{DESK}", json=long_name)).status_code == 422


@asynccontextmanager
async def connect(app: FastAPI) -> AsyncIterator[ClientSession]:
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    async with (
        http,
        app.state.mcp.session_manager.run(),
        streamable_http_client("http://localhost/mcp", http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


async def test_mcp_has_aggregates_and_no_mac_or_ip(app: FastAPI, session: Session) -> None:
    seed(session)
    async with connect(app) as client:
        result = await client.call_tool("get_network_overview", {})

    assert result.is_error is False
    assert result.structured_content == {
        "online": 3,
        "unknown_online": 1,
        "known_online_names": ["Alex phone", "Desktop"],
        "who_is_home": ["Alex phone", "Desktop"],
    }
    text = str(result.structured_content) + "".join(str(c) for c in result.content)
    for secret in (PHONE, DESK, STRANGER, "192.0.2.", "host-"):
        assert secret not in text


async def test_mcp_unavailable_without_devices(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_network_overview", {})
    assert result.structured_content == {"available": False, "reason": "no devices yet"}


def test_network_badge_counts_online_and_flags_unknown(session: Session, clock: FixedClock) -> None:
    from homeserver.source_pages import default_badges

    badge = next(b for b in default_badges.all() if b.id == "network")
    settings = Settings(database_url="postgresql://u@h/db", home_lat=1, home_lon=1)
    repo = Repository(session)
    assert badge.count_fn is not None and badge.attention_fn is not None
    assert (
        badge.count_fn(repo, settings, clock) == 0
        and badge.attention_fn(repo, settings, clock) is False
    )

    seed(session)
    assert badge.count_fn(repo, settings, clock) == 3
    assert badge.attention_fn(repo, settings, clock) is True
    repo.set_device_label(STRANGER, "Printer", True, NOW)
    assert badge.attention_fn(repo, settings, clock) is False


def change(session: Session, mac: str, online: bool, when: datetime) -> None:
    Repository(session).upsert_record(
        Record(
            "network",
            "presence_change",
            f"{mac}@{when.isoformat()}",
            {"mac": mac, "online": online},
            when,
        )
    )


def seed_presence(session: Session) -> None:
    change(session, PHONE, True, NOW - timedelta(days=5))
    change(session, PHONE, False, NOW - timedelta(days=3, hours=2))
    change(session, PHONE, True, NOW - timedelta(days=3, hours=1))
    change(session, PHONE, False, NOW - timedelta(days=1))  # 15 min Wi-Fi sleep
    change(session, PHONE, True, NOW - timedelta(days=1) + timedelta(minutes=15))
    session.flush()


async def test_rest_presence_streak(app: FastAPI, session: Session) -> None:
    app.state.settings.presence_device_macs = PHONE
    seed_presence(session)
    body = (await call(app, "GET", "/presence/streak")).json()
    assert body["status"] == "ok" and body["streak_days"] == 3
    assert PHONE not in str(body)
    assert (await call(app, "GET", "/presence/streak?days=0")).status_code == 422


async def test_rest_presence_unknown_without_device(app: FastAPI, session: Session) -> None:
    seed_presence(session)
    body = (await call(app, "GET", "/presence/streak")).json()
    assert body["status"] == "unknown" and body["streak_days"] is None


async def test_mcp_indoor_streak(app: FastAPI, session: Session) -> None:
    app.state.settings.presence_device_macs = PHONE
    seed_presence(session)
    async with connect(app) as client:
        result = await client.call_tool("get_indoor_streak", {})
    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["status"] == "ok"
    assert result.structured_content["streak_days"] == 3
    assert PHONE not in str(result.structured_content)


async def test_mcp_indoor_streak_unknown_without_device(app: FastAPI, session: Session) -> None:
    seed_presence(session)
    async with connect(app) as client:
        result = await client.call_tool("get_indoor_streak", {})
    assert result.structured_content is not None
    assert result.structured_content["status"] == "unknown"


def seed_forecast(session: Session) -> None:
    first = NOW.replace(hour=11, minute=0, second=0, microsecond=0)
    rows = [
        {
            "time": (first + timedelta(hours=i)).replace(tzinfo=None).isoformat(timespec="minutes"),
            "temp_c": 6.0,
            "precip_mm": 0.0,
            "wind_kmh": 10.0,
        }
        for i in range(30)
    ]
    Repository(session).upsert_record(
        Record(
            "weather_forecast",
            "forecast_snapshot",
            f"best_match-{NOW.date()}",
            {"day": str(NOW.date()), "model": "best_match", "hours": rows},
            NOW,
        )
    )
    session.flush()


async def test_rest_fresh_air_suggests_after_indoor_days_and_hides_macs(
    app: FastAPI, session: Session
) -> None:
    app.state.settings.presence_device_macs = PHONE
    seed_presence(session)
    seed_forecast(session)
    body = (await call(app, "GET", "/presence/fresh-air")).json()
    assert body["streak_days"] == 3
    assert body["text"].startswith("3 days indoors; ") and "dry and mild" in body["text"]
    assert body["starts_at"] and body["ends_at"]
    assert PHONE not in str(body)


async def test_rest_fresh_air_silent_after_an_away_block(app: FastAPI, session: Session) -> None:
    app.state.settings.presence_device_macs = PHONE
    seed_presence(session)
    seed_forecast(session)
    change(session, PHONE, False, NOW - timedelta(hours=2))
    change(session, PHONE, True, NOW - timedelta(hours=1))
    session.flush()
    body = (await call(app, "GET", "/presence/fresh-air")).json()
    assert body["streak_days"] == 0 and body["text"] is None


async def test_rest_fresh_air_silent_without_slot_or_device(app: FastAPI, session: Session) -> None:
    seed_presence(session)
    seed_forecast(session)
    body = (await call(app, "GET", "/presence/fresh-air")).json()
    assert body["streak_days"] is None and body["text"] is None
    session.execute(delete(RecordRow).where(RecordRow.source == "weather_forecast"))
    app.state.settings.presence_device_macs = PHONE
    body = (await call(app, "GET", "/presence/fresh-air")).json()
    assert body["streak_days"] == 3 and body["text"] is None
