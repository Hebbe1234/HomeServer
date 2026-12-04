import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.queries import get_commute
from homeserver.rhythms import get_overdue_rhythms
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "daykind" / "nager_dk_2027.json"
URL_2026 = "https://date.nager.at/api/v3/PublicHolidays/2026/DK"
URL_2027 = "https://date.nager.at/api/v3/PublicHolidays/2027/DK"
NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)  # Monday after Christmas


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


def _nager_2026() -> list[dict[str, object]]:
    def day(d: str, name: str) -> dict[str, object]:
        return {"date": d, "localName": name, "name": name, "types": ["Public"]}

    return [day("2026-12-25", "Juledag"), day("2026-12-26", "2. juledag")]


def _mock_nager() -> respx.MockRouter:
    router = respx.mock(assert_all_called=False)
    router.get(URL_2026).mock(return_value=httpx.Response(200, json=_nager_2026()))
    router.get(URL_2027).mock(
        return_value=httpx.Response(200, json=json.loads(FIXTURE.read_text(encoding="utf-8")))
    )
    return router


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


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


async def test_rest_lists_kinds_and_holiday_names(app: FastAPI) -> None:
    with _mock_nager():
        response = await get(app, "/calendar/day-kinds?from=2026-12-24&to=2026-12-28")

    assert response.status_code == 200
    assert response.json()["days"] == [
        {"date": "2026-12-24", "kind": "workday", "holiday_name": None},
        {"date": "2026-12-25", "kind": "holiday", "holiday_name": "Juledag"},
        {"date": "2026-12-26", "kind": "holiday", "holiday_name": "2. juledag"},
        {"date": "2026-12-27", "kind": "weekend", "holiday_name": None},
        {"date": "2026-12-28", "kind": "workday", "holiday_name": None},
    ]


async def test_rest_spans_a_year_end_and_marks_bridge_days(app: FastAPI) -> None:
    with _mock_nager():
        response = await get(app, "/calendar/day-kinds?from=2027-05-06&to=2027-05-08")

    assert [(d["date"], d["kind"]) for d in response.json()["days"]] == [
        ("2027-05-06", "holiday"),  # Kristi Himmelfartsdag
        ("2027-05-07", "bridge"),
        ("2027-05-08", "weekend"),
    ]


async def test_rest_defaults_to_the_next_31_days(app: FastAPI) -> None:
    with _mock_nager():
        response = await get(app, "/calendar/day-kinds")

    days = response.json()["days"]
    assert len(days) == 31
    assert days[0]["date"] == "2026-12-28"


async def test_rest_rejects_bad_ranges(app: FastAPI) -> None:
    assert (await get(app, "/calendar/day-kinds?from=2026-12-28&to=2026-12-01")).status_code == 422
    assert (await get(app, "/calendar/day-kinds?from=2026-01-01&to=2027-12-31")).status_code == 422
    assert (await get(app, "/calendar/day-kinds?from=nope")).status_code == 422


async def test_rest_works_offline_with_easter_rules(app: FastAPI) -> None:
    with respx.mock:
        respx.get(URL_2026).mock(return_value=httpx.Response(503))
        response = await get(app, "/calendar/day-kinds?from=2026-12-25&to=2026-12-25")

    assert response.json()["days"][0]["kind"] == "holiday"


async def test_mcp_matches_rest(app: FastAPI) -> None:
    with _mock_nager():
        rest = (await get(app, "/calendar/day-kinds?from=2026-12-24&to=2026-12-28")).json()
        async with connect(app) as client:
            result = await client.call_tool(
                "get_day_kinds", {"from_date": "2026-12-24", "to_date": "2026-12-28"}
            )

    assert result.is_error is False
    assert result.structured_content == rest


async def test_mcp_rejects_a_bad_date(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_day_kinds", {"from_date": "tomorrow"})

    assert result.is_error is True


def _drive(session: Session, at: datetime, travel: int) -> None:
    Repository(session).upsert_record(
        Record(
            "commute",
            "drive_time",
            at.isoformat(),
            {
                "direction": "work_to_home",
                "travel_seconds": travel,
                "no_traffic_seconds": travel,
                "delay_seconds": 0,
            },
            at,
        )
    )


def test_commute_typical_ignores_a_holiday_friday(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    # Fridays 15:xx Copenhagen: Dec 4, 11 and 18 are ordinary; Dec 25 (Juledag) was empty roads.
    for days_back, travel in ((24, 1200), (17, 1500), (10, 1800), (3, 300)):
        _drive(session, NOW - timedelta(days=days_back, hours=-2), travel)
    Repository(session).mark_success("commute", NOW - timedelta(days=3))
    session.flush()

    result = get_commute(Repository(session), settings, clock, 30)

    assert result is not None
    [direction] = result.directions
    assert [(b.weekday, b.median_travel_seconds, b.samples) for b in direction.typical] == [
        (4, 1500.0, 3)
    ]
    assert [(s.weekday, s.median_travel_seconds, s.samples) for s in direction.typical_slots] == [
        (4, 1500.0, 3)
    ]
    assert direction.latest.travel_seconds == 300  # the latest drive is still reported


def test_rhythm_is_not_overdue_because_of_a_holiday_stretch(
    settings: Settings, session: Session, clock: FixedClock
) -> None:
    # Weekly on Fridays; last seen Dec 18, so 10 days ago: overdue (1.43) unless Dec 25 and 26
    # (public holidays) are left out, which makes it 8 / 7.
    repo = Repository(session)
    for n in range(4):
        at = datetime(2026, 12, 18, 9, 0, tzinfo=UTC) - timedelta(days=7 * n)
        event = {"id": f"c{n}", "summary": "Climbing", "start": at.isoformat(), "all_day": False}
        repo.upsert_record(Record("gcal", "event_history", f"c{n}", event, at))
    session.flush()

    assert get_overdue_rhythms(repo, settings, clock) == []
    assert [r.title for r in get_overdue_rhythms(repo, settings, clock, 1.0)] == ["Climbing"]
