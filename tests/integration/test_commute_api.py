from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.commute import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_commute
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 24, 15, 0, tzinfo=UTC)  # Tuesday 16:00 Copenhagen


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def app(settings: Settings, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def drive(session: Session, at: datetime, direction: str, travel: int, delay: int = 0) -> None:
    Repository(session).upsert_record(
        Record(
            "commute",
            "drive_time",
            at.isoformat(),
            {
                "direction": direction,
                "travel_seconds": travel,
                "no_traffic_seconds": travel - delay,
                "delay_seconds": delay,
            },
            at,
        )
    )


def seed(session: Session) -> None:
    # Tuesdays 15:xx Copenhagen (14:xx UTC), work -> home: 1200, 1500, 1800 -> median 1500.
    drive(session, NOW - timedelta(days=14, minutes=10), "work_to_home", 1200)
    drive(session, NOW - timedelta(days=7, minutes=10), "work_to_home", 1800, 300)
    drive(session, NOW - timedelta(minutes=10), "work_to_home", 1500, 100)
    # Wednesday morning, home -> work.
    drive(session, NOW - timedelta(days=6, hours=7), "home_to_work", 900)
    # Older than the default 14-day window.
    drive(session, NOW - timedelta(days=30), "work_to_home", 5000)
    Repository(session).mark_success("commute", NOW - timedelta(minutes=10))
    session.flush()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def test_query_none_when_no_data(settings: Settings, session: Session, clock: FixedClock) -> None:
    assert get_commute(Repository(session), settings, clock, 15) is None


def test_query_latest_typical_and_worst(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    seed(session)

    result = get_commute(Repository(session), settings, clock, 15)

    assert result is not None
    assert [d.direction for d in result.directions] == ["home_to_work", "work_to_home"]
    w2h = result.directions[1]
    assert w2h.latest.travel_seconds == 1500
    assert w2h.latest.delay_seconds == 100
    assert [(b.weekday, b.hour, b.median_travel_seconds, b.samples) for b in w2h.typical] == [
        (1, 15, 1500.0, 3)
    ]
    assert w2h.worst is not None
    assert w2h.worst.travel_seconds == 1800
    assert w2h.worst.observed_at == NOW - timedelta(days=7, minutes=10)
    h2w = result.directions[0]
    assert [(b.weekday, b.hour) for b in h2w.typical] == [(2, 9)]
    assert result.stale is False
    assert result.as_of == NOW - timedelta(minutes=10)


def test_query_marks_stale(settings: Settings, session: Session) -> None:
    seed(session)
    later = FixedClock(NOW + timedelta(days=3))

    result = get_commute(Repository(session), settings, later, 60)

    assert result is not None
    assert result.stale is True


async def test_rest_404_when_empty(app: FastAPI) -> None:
    response = await get(app, "/commute")

    assert response.status_code == 404
    assert response.json() == {"detail": "no commute data yet"}


async def test_rest_returns_data(app: FastAPI, session: Session) -> None:
    seed(session)

    response = await get(app, "/commute?days=15")

    assert response.status_code == 200
    body = response.json()
    assert body["stale"] is False
    w2h = next(d for d in body["directions"] if d["direction"] == "work_to_home")
    assert w2h["latest"]["travel_seconds"] == 1500
    assert w2h["typical"] == [
        {"weekday": 1, "hour": 15, "median_travel_seconds": 1500.0, "samples": 3}
    ]
    assert w2h["worst"]["travel_seconds"] == 1800
    assert w2h["live"] is True and w2h["age_minutes"] == 10
    assert w2h["verdict"] == "learning"
    assert w2h["typical_slots"] == [
        {"weekday": 1, "slot": 31, "median_travel_seconds": 1500.0, "samples": 3}
    ]


async def test_rest_rejects_bad_days(app: FastAPI) -> None:
    assert (await get(app, "/commute?days=0")).status_code == 422
    assert (await get(app, "/commute?days=400")).status_code == 422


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


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:
    seed(session)
    rest = (await get(app, "/commute?days=15")).json()

    async with connect(app) as client:
        result = await client.call_tool("get_commute", {"days": 15})

    assert result.is_error is False
    assert result.structured_content is not None
    mcp = dict(result.structured_content)
    assert mcp.pop("detours") == []  # the optional MCP-only field; /commute is unchanged
    assert mcp == rest


async def test_mcp_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_commute", {})

    assert result.structured_content == {"available": False, "reason": "no commute data yet"}


def _verdict_session(session: Session, count: int, latest: int, latest_age_min: int = 5) -> None:
    # Tuesdays 15:30-15:59 Copenhagen (slot 31), work -> home: `count - 1` samples of 1200 s on
    # earlier Tuesdays, then the latest one.
    for i in range(1, count):
        drive(session, NOW - timedelta(days=7 * i, minutes=10), "work_to_home", 1200)
    drive(session, NOW - timedelta(minutes=latest_age_min), "work_to_home", latest)
    Repository(session).mark_success("commute", NOW - timedelta(minutes=latest_age_min))
    session.flush()


def test_verdict_learning_with_four_samples(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    _verdict_session(session, 4, 1800)
    result = get_commute(Repository(session), settings, clock, 60)
    assert result is not None
    d = result.directions[0]
    assert (d.verdict, d.live, d.age_minutes) == ("learning", True, 5)


def test_verdict_much_slower_with_five_samples(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    _verdict_session(session, 5, 1800)  # median of 1200 x4 and 1800 is 1200: +10 min, +50 %
    result = get_commute(Repository(session), settings, clock, 60)
    assert result is not None
    d = result.directions[0]
    assert d.verdict == "much_slower"
    assert d.typical_now == 1200.0
    assert d.typical_now_samples == 5
    assert d.delta_seconds == 600.0


def test_old_sample_is_not_live(settings: Settings, session: Session, clock: FixedClock) -> None:
    _verdict_session(session, 5, 1800, latest_age_min=25)
    result = get_commute(Repository(session), settings, clock, 60)
    assert result is not None
    d = result.directions[0]
    assert (d.live, d.age_minutes, d.verdict) == (False, 25, None)


def test_slots_and_next_typical(settings: Settings, session: Session, clock: FixedClock) -> None:
    seed(session)  # Tuesdays 15:50 local (slot 31) work -> home: 1200, 1800, 1500
    result = get_commute(Repository(session), settings, clock, 15)
    assert result is not None
    w2h = result.directions[1]
    assert [(b.weekday, b.slot, b.median_travel_seconds, b.samples) for b in w2h.typical_slots] == [
        (1, 31, 1500.0, 3)
    ]
    # NOW is Tuesday 16:00 local, inside the 15:00-17:30 window, which has not ended: that is next.
    assert w2h.next_typical is not None
    assert w2h.next_typical.worst_slot_start == "15:30"
    assert w2h.next_typical.median_travel_seconds == 1500.0
    # The morning direction's next window is tomorrow (Wednesday) 06:30, with a Wednesday 09:xx
    # sample outside it, so nothing typical yet.
    assert result.directions[0].next_typical is None


def _slow_drive(
    session: Session,
    at: datetime,
    lost: float,
    kind: str,
    label: str,
    venue: str | None,
    direction: str = "work_to_home",
) -> None:
    Repository(session).upsert_record(
        Record(
            "commute",
            "slow_drive",
            f"{direction}|{at.isoformat()}",
            {
                "direction": direction,
                "minutes_lost": lost,
                "cause_kind": kind,
                "cause_label": label,
                "venue": venue,
            },
            at,
        )
    )


async def test_rest_cause_null_when_not_slow(app: FastAPI, session: Session) -> None:
    _verdict_session(session, 6, 1200)
    w2h = (await get(app, "/commute?days=60")).json()["directions"][0]
    assert w2h["verdict"] == "normal"
    assert w2h["cause"] is None and w2h["minutes_lost"] is None


async def test_rest_cause_no_known_cause_when_slow(app: FastAPI, session: Session) -> None:
    _verdict_session(session, 6, 1800)
    w2h = (await get(app, "/commute?days=60")).json()["directions"][0]
    assert w2h["verdict"] == "much_slower"
    assert (w2h["cause"], w2h["minutes_lost"]) == ("no known cause", 10.0)


async def test_rest_cause_from_stored_record_and_mcp_same(app: FastAPI, session: Session) -> None:
    _verdict_session(session, 6, 1800)
    at = NOW - timedelta(minutes=5)
    _slow_drive(session, at, 10.0, "event", "Ice hockey at Gigantium 17:30", "Gigantium")
    session.flush()
    rest = (await get(app, "/commute?days=60")).json()
    assert rest["directions"][0]["cause"] == "Ice hockey at Gigantium 17:30"
    async with connect(app) as client:
        result = await client.call_tool("get_commute", {"days": 60})
    assert result.structured_content is not None
    assert {k: v for k, v in result.structured_content.items() if k != "detours"} == rest


async def test_causes_empty_history(app: FastAPI) -> None:
    response = await get(app, "/commute/causes")
    assert response.status_code == 200 and response.json() == []
    async with connect(app) as client:
        result = await client.call_tool("get_commute_causes", {})
    assert result.is_error is False


async def test_causes_aggregation_and_repeat_flag(app: FastAPI, session: Session) -> None:
    for i, lost in enumerate((10.0, 12.0, 8.0)):
        at = NOW - timedelta(days=i + 1)
        _slow_drive(session, at, lost, "event", "x", "Gigantium")
    for i in range(2):
        _slow_drive(session, NOW - timedelta(days=10 + i), 6.0, "weather", "rain", None)
    _slow_drive(session, NOW - timedelta(weeks=20), 9.0, "event", "old", "Gigantium")
    session.flush()

    body = (await get(app, "/commute/causes?weeks=8")).json()

    assert [(c["cause"], c["count"], c["avg_minutes_lost"], c["repeat"]) for c in body] == [
        ("Gigantium", 3, 10.0, True),
        ("weather", 2, 6.0, False),
    ]
    assert body[0]["last_seen"].startswith((NOW - timedelta(days=1)).strftime("%Y-%m-%d"))
    async with connect(app) as client:
        result = await client.call_tool("get_commute_causes", {"weeks": 8})
    assert result.structured_content == {"result": body}


async def test_causes_rejects_bad_weeks(app: FastAPI) -> None:
    assert (await get(app, "/commute/causes?weeks=0")).status_code == 422
