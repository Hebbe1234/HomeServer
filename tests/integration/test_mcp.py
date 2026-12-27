from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import respx
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.guest_mode import ManualGuest, save_manual
from homeserver.main import create_app
from homeserver.sources.base import Record, SourceRegistry, run_source
from homeserver.sources.weather.source import WeatherSource
from homeserver.store.models import FieldFillRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock, open_meteo_payload

URL = "https://api.open-meteo.com/v1/forecast"
T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)


@pytest.fixture
def source(settings: Settings) -> WeatherSource:
    return WeatherSource(
        settings.home_lat,
        settings.home_lon,
        settings.weather_interval_minutes,
        settings.weather_max_age_minutes,
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0 + timedelta(minutes=5))


@pytest.fixture
def app(
    settings: Settings, source: WeatherSource, session: Session, clock: FixedClock
) -> AsyncIterator[FastAPI]:
    registry = SourceRegistry()
    registry.register(source)
    app = create_app(settings, registry=registry, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    # One session is shared across threads here, so record wish-log rows inline.
    app.state.wish_log.record_in_background = app.state.wish_log.record
    yield app  # type: ignore[misc]
    app.state.engine.dispose()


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


async def test_lists_tools(app: FastAPI) -> None:
    async with connect(app) as client:
        tools = await client.list_tools()

    names = {t.name for t in tools.tools}
    assert {
        "get_weather",
        "get_forecast_skill",
        "source_status",
        "list_tasks",
        "list_events",
        "get_today",
        "get_library",
        "get_task_graveyard",
        "get_overdue_rhythms",
        "get_day_kinds",
        "get_bridge_days",
        "get_task_history",
        "get_electricity_prices",
        "get_server_health_status",
        "get_squeeze",
        "get_runway",
        "get_data_diet",
        "get_daily_brief",
        "get_whats_on",
        "get_film_night",
        "get_network_overview",
        "get_reentry",
        "get_light",
        "get_pocket",
        "get_nature",
        "get_folketing",
        "get_errata",
        "get_almanac",
        "get_dead_series",
        "get_novelty",
        "get_box_pet",
        "get_standing_orders",
        "get_company",
        "get_edition",
        "get_breaking_news",
        "get_wish_log",
        "get_pruning_review",
        "search_backlog",
        "get_ship_clock",
        "get_unblock",
        "get_dark_launches",
        "get_shipped",
        "get_agent_yield",
        "get_fjord",
        "get_line_quality",
        "get_meter",
        "get_ark_link",
        "get_night_shift",
        "get_quest",
        "get_week_margin",
        "get_horizon",
        "get_event_dossier",
        "get_data_gaps",
        "get_pencilled",
        "get_sealed",
        "get_fresh_start",
        "get_moot",
        "get_stockpile",
        "get_sky_tonight",
        "get_commute_causes",
        "search",
    } <= names
    writes = {
        "add_birthday",
        "add_gift_idea",
        "add_goal",
        "add_goal_entry",
        "add_recipe",
        "add_tripwire",
        "add_wish",
        "answer_wish",
        "cancel_tripwire",
        "log_papercut",
        "plan_meal",
        "push_grocery_list",
    }
    assert writes <= names
    assert "upcoming_birthdays" in names
    assert all(
        t.annotations and t.annotations.read_only_hint for t in tools.tools if t.name not in writes
    )
    for t in tools.tools:
        if t.name in writes:
            assert t.annotations is not None
            assert t.annotations.read_only_hint is False
            assert t.annotations.destructive_hint is False
            assert "write" in (t.description or "").lower()


async def test_get_weather_returns_stored_observation(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=open_meteo_payload())
        await run_source(source, Repository(session), clock)

    async with connect(app) as client:
        result = await client.call_tool("get_weather", {})

    assert result.is_error is False
    assert result.structured_content == {
        "temperature_c": 7.4,
        "wind_kmh": 12.6,
        "weather_code": 3,
        "as_of": "2026-11-22T10:00:00Z",
        "stale": False,
    }


async def test_get_weather_includes_last_error_when_source_failing(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=open_meteo_payload())
        await run_source(source, Repository(session), clock)
        respx.get(URL).respond(status_code=503)
        await run_source(source, Repository(session), clock)

    async with connect(app) as client:
        result = await client.call_tool("get_weather", {})

    assert result.structured_content is not None
    assert result.structured_content["temperature_c"] == 7.4
    assert "503" in result.structured_content["last_error"]


async def test_get_weather_unavailable_includes_last_error(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(status_code=503)
        await run_source(source, Repository(session), clock)

    async with connect(app) as client:
        result = await client.call_tool("get_weather", {})

    assert result.structured_content is not None
    assert result.structured_content["available"] is False
    assert "503" in result.structured_content["last_error"]


async def test_get_weather_reports_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_weather", {})

    assert result.structured_content == {"available": False, "reason": "no weather data yet"}


async def test_source_status_shows_error_after_failed_fetch(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(status_code=503)
        await run_source(source, Repository(session), clock)

    async with connect(app) as client:
        result = await client.call_tool("source_status", {})

    assert result.structured_content is not None
    [entry] = result.structured_content["result"]
    assert entry["source"] == "weather"
    assert entry["last_success"] is None
    assert "503" in entry["last_error"]
    assert "55.68" not in entry["last_error"]
    assert "12.57" not in entry["last_error"]


async def test_source_status_formats_last_success_as_utc_z(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=open_meteo_payload())
        await run_source(source, Repository(session), clock)

    async with connect(app) as client:
        result = await client.call_tool("source_status", {})

    assert result.structured_content is not None
    [entry] = result.structured_content["result"]
    assert entry["last_success"] == clock.now().astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def test_source_status_for_source_that_has_not_run(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("source_status", {})

    assert result.structured_content is not None
    assert result.structured_content["result"] == [
        {
            "source": "weather",
            "last_success": None,
            "last_error": None,
            "last_attempt": None,
            "stale": True,
        }
    ]


async def test_source_status_includes_field_warnings(app: FastAPI, session: Session) -> None:
    for back in range(1, 35):
        session.add(
            FieldFillRow(
                source="weather",
                field="temperature",
                day=date(2026, 11, 22) - timedelta(days=back),
                filled=0 if back <= 3 else 97,
                total=100,
            )
        )
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("source_status", {})

    assert result.structured_content is not None
    [entry] = result.structured_content["result"]
    [warning] = entry["field_warnings"]
    assert warning["text"] == "weather: temperature empty for 3 days, was 97% filled"


async def test_source_status_matches_rest_sources(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=open_meteo_payload())
        await run_source(source, Repository(session), clock)
        respx.get(URL).respond(status_code=503)
        await run_source(source, Repository(session), clock)

    async with connect(app) as client:
        result = await client.call_tool("source_status", {})
    rest = await httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ).get("/sources")

    assert result.structured_content is not None
    assert result.structured_content["result"] == rest.json()
    [entry] = rest.json()
    assert entry["stale"] is False
    assert entry["last_error"] is not None


async def test_source_status_reports_stale_and_last_attempt(
    app: FastAPI, session: Session, source: WeatherSource, clock: FixedClock
) -> None:
    with respx.mock:
        respx.get(URL).respond(json=open_meteo_payload())
        await run_source(source, Repository(session), clock)
    clock.advance(timedelta(hours=2))

    async with connect(app) as client:
        result = await client.call_tool("source_status", {})

    assert result.structured_content is not None
    [entry] = result.structured_content["result"]
    assert entry["stale"] is True
    assert entry["last_attempt"] == "2026-11-22T10:05:00Z"


async def test_mcp_session_runs_in_app_lifespan(settings: Settings, clock: FixedClock) -> None:
    app = create_app(settings, registry=SourceRegistry(), clock=clock)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
            init = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "t", "version": "0"},
                },
            }
            response = await http.post(
                "/mcp",
                json=init,
                headers={"accept": "application/json, text/event-stream"},
            )
            health = await http.get("/health")
    app.state.engine.dispose()

    assert response.status_code == 200
    assert health.status_code == 200


async def test_unknown_path_returns_fastapi_json_404(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        response = await http.get("/nope")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"detail": "Not Found"}


async def test_trailing_slash_on_rest_route_redirects(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        response = await http.get("/weather/current/")

    assert response.status_code == 307
    assert response.headers["location"].endswith("/weather/current")


async def test_list_tasks_returns_stored_tasks(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    task = {"id": "1", "content": "buy milk", "due": "2026-11-23", "priority": 4, "project_id": "p"}
    Repository(session).upsert_record(
        Record("todoist", "task_snapshot", T0.isoformat(), {"tasks": [task]}, T0)
    )
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("list_tasks", {})

    assert result.is_error is False
    assert result.structured_content == {
        "tasks": [{**task, "labels": []}],
        "as_of": "2026-11-22T10:00:00Z",
        "stale": False,
    }


async def test_list_tasks_reports_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("list_tasks", {})

    assert result.structured_content == {"available": False, "reason": "no task data yet"}


async def test_list_events_returns_stored_events_in_order(app: FastAPI, session: Session) -> None:
    def event(event_id: str, start: str) -> dict[str, object]:
        return {"id": event_id, "summary": event_id, "start": start, "end": start, "all_day": False}

    first, second = event("a", "2026-11-23T08:00:00+00:00"), event("b", "2026-11-23T09:00:00+00:00")
    Repository(session).upsert_record(
        Record("gcal", "event_snapshot", T0.isoformat(), {"events": [second, first]}, T0)
    )
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("list_events", {})

    assert result.is_error is False
    assert result.structured_content == {
        "events": [first, second],
        "as_of": "2026-11-22T10:00:00Z",
        "stale": False,
    }


async def test_list_events_reports_unavailable_when_empty(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("list_events", {})

    assert result.structured_content == {"available": False, "reason": "no event data yet"}


async def test_get_today_returns_the_merged_day(app: FastAPI, session: Session) -> None:
    Repository(session).upsert_record(
        Record(
            "todoist",
            "task_snapshot",
            T0.isoformat(),
            {
                "tasks": [
                    {
                        "id": "t1",
                        "content": "Book train",
                        "due": "2026-11-22",
                        "priority": 1,
                        "project_id": "p",
                    }
                ]
            },
            T0,
        )
    )
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("get_today", {})
        other = await client.call_tool("get_today", {"date": "2026-11-23"})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["date"] == "2026-11-22"
    assert [i["id"] for i in body["items"]] == ["t1"]
    assert other.structured_content is not None and other.structured_content["date"] == "2026-11-23"


async def test_get_today_rejects_a_bad_date(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_today", {"date": "next tuesday"})

    assert result.is_error is True


async def test_get_today_leaves_out_tasks_labelled_gemt(app: FastAPI, session: Session) -> None:
    def task(task_id: str, labels: list[str]) -> dict[str, object]:
        return {
            "id": task_id,
            "content": task_id,
            "due": "2026-11-22",
            "priority": 1,
            "project_id": "p",
            "labels": labels,
        }

    Repository(session).upsert_record(
        Record(
            "todoist",
            "task_snapshot",
            T0.isoformat(),
            {"tasks": [task("hidden", ["gemt"]), task("shown", [])]},
            T0,
        )
    )
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("get_today", {})

    assert result.structured_content is not None
    assert [i["id"] for i in result.structured_content["items"]] == ["shown"]


async def test_get_library_returns_status(app: FastAPI, session: Session) -> None:
    Repository(session).upsert_record(
        Record(
            "library",
            "library_snapshot",
            "snapshot",
            {
                "loans": [{"id": "l1", "title": "rec-1", "due": "2026-11-20"}],
                "reservations": [
                    {"id": "r1", "title": "rec-3", "state": "ready", "pickup_by": "2026-11-28"}
                ],
            },
            T0,
        )
    )
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("get_library", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    # Additive only: the old keys keep their values, new details are null when missing.
    assert body["loans"][0]["id"] == "l1"
    assert body["loans"][0]["due"] == "2026-11-20"
    assert body["loans"][0]["overdue"] is True
    assert body["loans"][0]["loan_type"] is None
    assert body["reservations"][0]["state"] == "ready"
    assert body["reservations"][0]["number_in_queue"] is None
    assert body["next_due"] == "2026-11-20"
    assert (body["overdue_count"], body["ready_count"], body["reservations_total"]) == (1, 1, 1)
    assert body["loans_total"] == 1
    assert body["stale"] is False
    assert "errand_walk" not in body  # no forecast, so no suggestion


async def test_get_library_unavailable(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_library", {})

    assert result.structured_content == {"available": False, "reason": "no library data yet"}


async def test_get_task_history_returns_per_day_counts(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    repo = Repository(session)
    repo.upsert_record(Record("todoist", "task_snapshot", "snapshot", {"tasks": []}, T0))
    at = clock.now() - timedelta(hours=1)
    payload = {"id": "1", "content": "secret", "project_id": "p"}
    repo.upsert_record(Record("todoist", "task_completed", f"1@{at.isoformat()}", payload, at))
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("get_task_history", {"days": 2})

    assert result.is_error is False
    assert result.structured_content == {
        "days": [
            {"day": "2026-11-22", "count": 1, "by_project": {"p": 1}},
            {"day": "2026-11-21", "count": 0, "by_project": {}},
        ]
    }
    assert "secret" not in str(result.structured_content)


async def test_get_task_history_unavailable_without_snapshots(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_task_history", {})

    assert result.structured_content == {"available": False, "reason": "no task data yet"}


async def test_get_electricity_prices_returns_rest_shape(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    first = datetime(2026, 11, 21, 23, 0, tzinfo=UTC)  # 2026-11-22 00:00 Copenhagen
    for i in range(24):
        at = first + timedelta(hours=i)
        repo.upsert_record(
            Record(
                "electricity",
                "spot_price",
                at.isoformat(),
                {"area": "DK1", "dkk_per_kwh": 1.0 + (i % 5)},
                at,
            )
        )
    repo.mark_success("electricity", T0)
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("get_electricity_prices", {"window": 2})

    body = result.structured_content
    assert body is not None
    assert body["day"] == "2026-11-22"
    assert len(body["hours"]) == 24
    assert body["window_hours"] == 2
    assert body["cheapest_window"]["average_dkk_per_kwh"] == 1.5
    assert body["current"]["dkk_per_kwh"] == 1.0 + (11 % 5)  # 11:05 Copenhagen
    assert body["stale"] is False


async def test_get_electricity_prices_unavailable_includes_last_error(
    app: FastAPI, session: Session
) -> None:
    Repository(session).mark_error("electricity", T0, "boom")
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("get_electricity_prices", {})

    assert result.structured_content == {
        "available": False,
        "reason": "no price data yet",
        "last_error": "boom",
    }


async def test_get_electricity_prices_rejects_bad_window(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_electricity_prices", {"window": 9})

    assert result.is_error


async def test_get_server_health_status_without_data_is_warn(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_server_health_status", {})

    assert result.structured_content is not None
    assert result.structured_content["status"] == "warn"
    assert result.structured_content["problems"][0]["message"] == "no metrics yet"


async def test_get_squeeze_on_an_empty_box_has_no_verdict(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_squeeze", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["verdict"] is None
    assert body["pressure"] is None and body["ledger"] is None


async def test_get_daily_brief_with_no_data_is_not_an_error(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_daily_brief", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["date"] == "2026-11-22"
    assert body["text"].startswith("Nothing planned today.")
    assert body["as_of"] == "2026-11-22T10:05:00Z"
    assert body["sections"] == {
        "lead": "Nothing planned today.",
        "weather": None,
        "schedule": [],
        "heads_up": [],
    }


async def test_birthdays_add_list_and_gift_idea(app: FastAPI) -> None:
    async with connect(app) as client:
        empty = await client.call_tool("upcoming_birthdays", {})
        added = await client.call_tool(
            "add_birthday", {"name": "Mette", "month": 12, "day": 1, "year": 1990}
        )
        gift = await client.call_tool("add_gift_idea", {"person": "mette", "text": "blue scarf"})
        upcoming = await client.call_tool("upcoming_birthdays", {"within_days": 14})
        later = await client.call_tool("upcoming_birthdays", {"within_days": 3})

    assert empty.is_error is False
    assert empty.structured_content == {"result": []}
    assert added.is_error is False
    assert gift.is_error is False
    assert upcoming.structured_content is not None
    [mette] = upcoming.structured_content["result"]
    assert mette["name"] == "Mette"
    assert mette["days_until"] == 9
    assert mette["turning"] == 36
    assert mette["gift_ideas"] == ["blue scarf"]
    assert later.structured_content == {"result": []}


async def test_add_gift_idea_unknown_and_ambiguous_names_error(app: FastAPI) -> None:
    async with connect(app) as client:
        await client.call_tool("add_birthday", {"name": "Mette Hansen", "month": 3, "day": 4})
        await client.call_tool("add_birthday", {"name": "Mette Olsen", "month": 5, "day": 6})
        unknown = await client.call_tool("add_gift_idea", {"person": "Lars", "text": "x"})
        ambiguous = await client.call_tool("add_gift_idea", {"person": "mette", "text": "x"})
        exact = await client.call_tool("add_gift_idea", {"person": "mette hansen", "text": "x"})

    assert unknown.is_error is True
    assert "Mette Hansen" in str(unknown.content)  # lists the known names
    assert ambiguous.is_error is True
    assert "Mette Hansen" in str(ambiguous.content)
    assert "Mette Olsen" in str(ambiguous.content)
    assert exact.is_error is False


async def test_add_birthday_rejects_invalid_input(app: FastAPI) -> None:
    async with connect(app) as client:
        bad = await client.call_tool("add_birthday", {"name": "X", "month": 2, "day": 30})
        empty = await client.call_tool("add_birthday", {"name": " ", "month": 1, "day": 1})

    assert bad.is_error is True
    assert empty.is_error is True


async def test_goals_add_and_log_entries(app: FastAPI) -> None:
    async with connect(app) as client:
        added = await client.call_tool(
            "add_goal",
            {
                "name": "Read",
                "target": 12,
                "unit": "books",
                "period_start": "2027-01-01",
                "period_end": "2027-12-31",
            },
        )
        assert added.structured_content is not None
        goal_id = added.structured_content["id"]
        entry = await client.call_tool("add_goal_entry", {"goal_id": goal_id, "amount": 1})
        films = await client.call_tool(
            "add_goal",
            {
                "name": "Films",
                "metric": "films_watched",
                "target": 5,
                "period_start": "2027-01-01",
                "period_end": "2027-12-31",
            },
        )
        assert films.structured_content is not None
        on_films = await client.call_tool(
            "add_goal_entry", {"goal_id": films.structured_content["id"], "amount": 1}
        )
        bad_metric = await client.call_tool(
            "add_goal",
            {
                "name": "X",
                "metric": "nope",
                "target": 1,
                "period_start": "2027-01-01",
                "period_end": "2027-02-01",
            },
        )
        bad_period = await client.call_tool(
            "add_goal",
            {
                "name": "X",
                "target": 1,
                "period_start": "2027-02-01",
                "period_end": "2027-01-01",
            },
        )

    assert added.is_error is False and entry.is_error is False
    assert entry.structured_content is not None and entry.structured_content["amount"] == 1
    assert on_films.is_error is True
    assert bad_metric.is_error is True
    assert bad_period.is_error is True


async def test_get_sleep_returns_rest_shape(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(
        Record(
            "garmin",
            "daily_summary",
            "2026-11-22",
            {"day": "2026-11-22", "sleep_seconds": 27000, "resting_hr": 50, "steps": 1},
            T0,
        )
    )
    repo.mark_success("garmin", T0)
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("get_sleep", {"days": 2})

    body = result.structured_content
    assert body is not None
    assert body["days"] == [
        {"day": "2026-11-21", "sleep_hours": None},
        {"day": "2026-11-22", "sleep_hours": 7.5},
    ]
    assert body["stale"] is False


async def test_get_weekly_review_returns_rest_shape_and_guidance(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_weekly_review", {})
        explicit = await client.call_tool("get_weekly_review", {"week_start": "2026-11-09"})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["week_start"] == "2026-11-09"
    assert set(body) >= {"week_start", "week_end", "sections", "sources_missing", "guidance"}
    guidance = body["guidance"]
    for phrase in ("300 words", "questions", "sources_missing", "does not call an LLM"):
        assert phrase in guidance
    assert explicit.structured_content is not None
    assert explicit.structured_content["week_start"] == "2026-11-09"


async def test_get_weekly_review_rejects_bad_week_start(app: FastAPI) -> None:
    async with connect(app) as client:
        not_date = await client.call_tool("get_weekly_review", {"week_start": "last week"})
        not_monday = await client.call_tool("get_weekly_review", {"week_start": "2026-11-10"})

    assert not_date.is_error is True
    assert not_monday.is_error is True


async def test_get_reentry_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_reentry", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["state"] == "none"
    assert set(body) >= {"state", "window", "day_one", "before", "back"}


async def test_get_light_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_light", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["status"] == "unknown"
    assert set(body) >= {"status", "daylight_hours", "text", "starts_at", "free_minutes"}


async def test_get_nature_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_nature", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["status"] == "unknown"
    assert set(body) >= {"status", "as_of", "notable", "top_species", "note"}


async def test_get_errata_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_errata", {})

    assert result.is_error is False
    body = result.structured_content
    assert body == {"kinds": [], "wrong": [], "line": None}


async def test_get_novelty_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_novelty", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["status"] == "unknown"
    assert set(body) >= {"status", "index", "domains", "stalest", "line", "note", "nudge"}


async def test_get_pocket_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_pocket", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["items"] == []
    assert set(body) >= {"items", "leave_by", "show_from", "return_time", "return_time_source"}


async def test_get_quest_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_quest", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["quest"] is None  # no What's on events stored
    assert body["reason"]


async def test_get_event_dossier_matches_rest(app: FastAPI, session: Session) -> None:
    from datetime import date

    from homeserver.store.repo import SearchDoc

    repo = Repository(session)
    event = {
        "id": "d1",
        "summary": "Fyrtårn besøg",
        "start": "2026-11-25T18:00:00+01:00",
        "end": "2026-11-25T19:00:00+01:00",
        "all_day": False,
    }
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [event]}, T0))
    repo.sync_search_source("todoist", [SearchDoc("t1", "Køb fyrtårn", "", date(2026, 11, 1))])
    session.flush()
    async with connect(app) as client:
        result = await client.call_tool("get_event_dossier", {"event_id": "d1"})
        bad = await client.call_tool("get_event_dossier", {"event_id": "nope"})

    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["related"][0]["ref"] == "t1"
    assert bad.is_error is True


async def test_get_horizon_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_horizon", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["empty"] is True
    assert body["next"] is None
    assert body["calendar_stale"] is True  # no calendar snapshot yet


async def test_get_night_shift_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_night_shift", {})
        bad = await client.call_tool("get_night_shift", {"since": "nonsense"})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert set(body) >= {"since", "until", "clamped"}
    assert bad.is_error is True


async def test_get_sky_tonight_says_not_shown_without_data(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_sky_tonight", {})

    assert result.is_error is False
    assert result.structured_content == {"shown": False}


async def test_get_timeline_returns_rest_shape_and_guidance(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_timeline", {})
        filtered = await client.call_tool(
            "get_timeline",
            {"from_date": "2026-11-20", "to_date": "2026-11-21", "sources": ["garmin"]},
        )

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert set(body) >= {"from", "to", "events", "truncated", "sources_missing", "guidance"}
    assert "narrower" in body["guidance"]
    assert filtered.structured_content is not None
    assert filtered.structured_content["from"] == "2026-11-20"
    assert filtered.structured_content["sources_missing"] == ["garmin"]


async def test_get_timeline_rejects_bad_input(app: FastAPI) -> None:
    async with connect(app) as client:
        bad_date = await client.call_tool("get_timeline", {"from_date": "yesterday"})
        bad_source = await client.call_tool("get_timeline", {"sources": ["bogus"]})
        too_long = await client.call_tool("get_timeline", {"from_date": "2026-01-01"})

    assert bad_date.is_error is True
    assert bad_source.is_error is True
    assert too_long.is_error is True


async def test_find_days_tool_returns_matching_days_and_guidance(
    app: FastAPI, session: Session
) -> None:
    at = datetime(2026, 11, 14, 9, 0, tzinfo=UTC)
    Repository(session).upsert_record(
        Record(
            "weather",
            "current",
            at.isoformat(),
            {"temperature_c": -1.0, "weather_code": 73, "wind_speed_kmh": 2.0},
            at,
        )
    )
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("find_days", {"condition": "snow"})
        bad = await client.call_tool("find_days", {"condition": "hail"})

    body = result.structured_content
    assert body is not None
    assert [d["day"] for d in body["days"]] == ["2026-11-14"]
    assert "truncated" in body and "guidance" in body
    assert bad.is_error is True


async def test_get_task_graveyard_lists_postponed_tasks(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    for n, due in enumerate(["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04"]):
        at = T0 - timedelta(days=4 - n)
        task = {"id": "1", "content": "stuck", "due": due, "priority": 1, "project_id": "p"}
        repo.upsert_record(Record("todoist", "task_snapshot", str(n), {"tasks": [task]}, at))
    session.flush()

    async with connect(app) as client:
        result = await client.call_tool("get_task_graveyard", {})

    assert result.is_error is False
    assert result.structured_content is not None
    assert [t["id"] for t in result.structured_content["tasks"]] == ["1"]
    assert result.structured_content["tasks"][0]["postponements"] == 3


async def test_get_task_graveyard_unavailable_without_snapshots(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_task_graveyard", {})

    assert result.structured_content == {"available": False, "reason": "no task data yet"}


async def test_get_overdue_rhythms_matches_the_rest_endpoint(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    for n in range(4):
        at = T0 - timedelta(days=60 + 42 * n)
        event = {"id": f"h{n}", "summary": "Haircut", "start": at.isoformat(), "all_day": False}
        repo.upsert_record(Record("gcal", "event_history", f"h{n}", event, at))
    session.flush()
    async with connect(app) as client:
        result = await client.call_tool("get_overdue_rhythms", {})
        bad = await client.call_tool("get_overdue_rhythms", {"limit": 0})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/rhythms/overdue")).json()

    assert result.is_error is False
    assert result.structured_content == rest
    assert rest["rhythms"][0]["title"] == "Haircut"
    assert bad.is_error is True


async def test_get_circle_matches_the_rest_endpoint(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    repo.add_person("Mette", 5, 17, None, None, T0)
    for n in range(4):
        at = T0 - timedelta(days=60 + 14 * n)
        event = {"id": f"m{n}", "summary": "Frokost med Mette", "start": at.isoformat()}
        repo.upsert_record(Record("gcal", "event_history", f"m{n}", event, at))
    session.flush()
    async with connect(app) as client:
        result = await client.call_tool("get_circle", {})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/circle")).json()

    assert result.is_error is False
    assert result.structured_content == rest
    assert rest["people"][0]["name"] == "Mette"


async def test_get_runway_matches_the_rest_endpoint(app: FastAPI, session: Session) -> None:
    payload = {
        "disks": [{"path": "/", "total_bytes": 100, "used_bytes": 50, "free_bytes": 50}],
        "backup_age_minutes": 4000.0,
    }
    Repository(session).upsert_record(
        Record("server", "metrics", "m1", payload, datetime(2026, 11, 22, 10, 0, tzinfo=UTC))
    )
    session.commit()
    async with connect(app) as client:
        result = await client.call_tool("get_runway", {})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/runway")).json()

    assert result.is_error is False
    mcp_items = result.structured_content["result"] if result.structured_content else None
    assert mcp_items == rest
    assert rest[0]["name"] == "backup"
    assert rest[0]["urgent"] is True


async def test_search_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("search", {"query": "lighthouse"})
        short = await client.call_tool("search", {"query": "a"})

    assert result.is_error is False
    assert result.structured_content == {"query": "lighthouse", "total": 0, "groups": []}
    assert short.is_error is False


async def test_get_data_gaps_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_data_gaps", {"days": 3})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["days"] == 3
    [weather] = body["sources"]
    assert weather["source"] == "weather"
    assert {d["state"] for d in weather["days"]} == {"unknown"}  # nothing logged yet


async def test_tripwires_add_list_and_cancel(app: FastAPI) -> None:
    predicate = {
        "source": "fuel",
        "field": "petrol_dkk_per_liter",
        "comparator": "<",
        "threshold": 13,
    }
    async with connect(app) as client:
        added = await client.call_tool("add_tripwire", {"text": "cheap", "predicate": predicate})
        assert added.structured_content is not None
        tid = added.structured_content["id"]
        bad = await client.call_tool(
            "add_tripwire", {"text": "x", "predicate": {**predicate, "source": "nope"}}
        )
        assert bad.is_error is True
        listed = await client.call_tool("list_tripwires", {})
        assert listed.structured_content is not None
        assert [t["id"] for t in listed.structured_content["tripwires"]] == [tid]
        assert "fuel" in listed.structured_content["vocabulary"]["sources"]
        assert (await client.call_tool("list_tripwires", {"state": "bogus"})).is_error is True
        assert (await client.call_tool("cancel_tripwire", {"tripwire_id": tid})).is_error is False
        assert (await client.call_tool("cancel_tripwire", {"tripwire_id": tid})).is_error is True
        listed = await client.call_tool("list_tripwires", {})
        assert listed.structured_content is not None
        assert listed.structured_content["tripwires"] == []


async def test_get_pencilled_returns_the_blocks(app: FastAPI, session: Session) -> None:
    Repository(session).upsert_record(
        Record(
            "todoist",
            "task_snapshot",
            "x",
            {
                "tasks": [
                    {
                        "id": "a",
                        "content": "Task a",
                        "due": None,
                        "priority": 1,
                        "project_id": "p",
                        "duration_minutes": 30,
                    }
                ]
            },
            T0,
        )
    )
    session.commit()
    async with connect(app) as client:
        result = await client.call_tool("get_pencilled", {})
        listed = await client.list_tools()

    assert result.is_error is False
    assert result.structured_content is not None
    assert [b["task_id"] for b in result.structured_content["blocks"]] == ["a"]
    assert "get_pencilled" in {t.name for t in listed.tools}


async def test_get_week_margin_matches_the_rest_endpoint(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_week_margin", {})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/week-margin")).json()

    assert result.is_error is False
    assert result.structured_content == rest
    assert len(rest["days"]) == 7
    assert rest["candidates"] == []


async def test_get_fjord_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_fjord", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert body["status"] == "unknown"
    assert set(body) >= {"status", "level_cm", "unusual", "basis", "threshold_cm", "month", "line"}


async def test_get_meter_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_meter", {})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/meter")).json()

    assert result.is_error is False
    assert result.structured_content == rest
    assert rest["status"] == "insufficient_data"


async def test_mcp_log_papercut(app: FastAPI) -> None:
    async with connect(app) as client:
        added = await client.call_tool("log_papercut", {"text": "ugly", "screen": "day"})
        assert added.is_error is False and added.structured_content is not None
        assert added.structured_content["screen"] == "day"
        empty = await client.call_tool("log_papercut", {})
        assert empty.is_error is False
    with app.state.open_repo() as repo:
        assert [p.text for p in repo.list_papercuts()] == ["ugly", None]


async def test_get_data_diet_matches_the_rest_endpoint(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    for i in range(4):
        at = datetime(2026, 12, 1 + i, 6, 0, tzinfo=UTC)
        payload = {
            "table": "t",
            "total_bytes": 1000 * (i + 1),
            "live_rows": 10,
            "day": at.date().isoformat(),
        }
        repo.upsert_record(Record("data_diet", "db_size_sample", f"t|{i}", payload, at))
    session.commit()
    async with connect(app) as client:
        result = await client.call_tool("get_data_diet", {})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/data-diet")).json()

    assert result.is_error is False
    assert result.structured_content == rest
    assert rest["enough_data"] is True
    assert rest["db_bytes_per_day"] == 1000.0


async def test_data_diet_endpoint_without_samples_says_not_enough(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        body = (await http.get("/data-diet")).json()

    assert body["enough_data"] is False
    assert body["message"] == "not enough data"


async def test_get_box_pet_matches_rest(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/pet")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_box_pet", {})

    assert result.is_error is False
    body = result.structured_content
    assert body is not None
    assert set(body) >= {"mood", "cause", "meters", "streak", "longest_streak", "accessories"}
    assert body == rest


async def test_get_standing_orders_matches_rest(app: FastAPI, session: Session) -> None:
    from homeserver.standing_orders_check import run_check
    from tests.helpers import T0

    repo = Repository(session)
    repo.add_cooling_item("Headphones", 900, None, T0, 14)
    run_check(repo, app.state.settings, FixedClock(T0), [])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/standing-orders")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_standing_orders", {})

    assert result.is_error is False
    assert result.structured_content == rest
    assert [g["kind"] for g in rest["groups"]] == ["cooling_off"]


async def test_get_company_matches_rest(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/company")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_company", {})

    assert result.is_error is False
    assert result.structured_content == rest
    assert rest["status"] == "unknown"


async def test_meal_tools(app: FastAPI) -> None:
    async with connect(app) as client:
        added = await client.call_tool(
            "add_recipe",
            {
                "name": "Pancakes",
                "servings": 4,
                "ingredients": [{"name": "milk", "qty": 2, "unit": "l"}],
            },
        )
        assert added.structured_content is not None
        rid = added.structured_content["id"]
        bad = await client.call_tool("add_recipe", {"name": " ", "servings": 4})
        assert bad.is_error is True
        planned = await client.call_tool("plan_meal", {"date": "2026-12-14", "recipe_id": rid})
        assert planned.is_error is False
        assert (
            await client.call_tool("plan_meal", {"date": "2026-12-15", "recipe_id": 999999})
        ).is_error
        assert (await client.call_tool("plan_meal", {"date": "2026-12-15"})).is_error
        plan = await client.call_tool("get_meal_plan", {"week": "2026-W51"})
        assert plan.structured_content is not None
        assert [e["date"] for e in plan.structured_content["plan"]] == ["2026-12-14"]
        assert plan.structured_content["grocery"] == [
            {"name": "milk", "qty": 2.0, "unit": "l", "text": "milk 2 l"}
        ]
        assert len(plan.structured_content["recipes"]) >= 1
        # no Todoist token in this app: a clear error, not a crash
        assert (await client.call_tool("push_grocery_list", {"week": "2026-W51"})).is_error is True


async def test_search_backlog_tool_matches_endpoint_payload(app: FastAPI, session: Session) -> None:
    from homeserver.backlog import BacklogIssue, backlog_search_out
    from homeserver.backlog_job import upsert_backlog

    upsert_backlog(
        Repository(session),
        [
            BacklogIssue(
                number=9301,
                title="Solar panel yield forecast",
                body="Predict the roof yield.",
                labels=("idea",),
                state="closed",
                state_reason="not_planned",
                closed_at=T0,
                updated_at=T0,
            )
        ],
    )
    session.flush()
    async with connect(app) as client:
        result = await client.call_tool("search_backlog", {"q": "solar panel yield"})

    assert result.is_error is False
    assert result.structured_content == backlog_search_out(Repository(session), "solar panel yield")
    assert result.structured_content["hits"][0]["number"] == 9301  # type: ignore[index]


async def test_get_folketing_returns_rest_shape(app: FastAPI) -> None:
    async with connect(app) as client:
        result = await client.call_tool("get_folketing", {})

    assert result.is_error is False
    assert result.structured_content == {"bills": [], "as_of": None}


def _mette_with_gift(session: Session) -> None:
    repo = Repository(session)
    p = repo.add_person("Mette Hansen", 5, 17, None, None, T0)
    repo.add_gift_idea(p.id, "Teapot", T0)
    session.flush()


async def test_get_person_matches_the_rest_endpoint(app: FastAPI, session: Session) -> None:
    _mette_with_gift(session)
    async with connect(app) as client:
        result = await client.call_tool("get_person", {"name": "mette"})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        rest = (await http.get("/people", params={"name": "Mette"})).json()

    assert result.is_error is False
    assert result.structured_content == rest
    assert rest["gift_ideas"] == ["Teapot"]


async def test_get_person_ambiguous_and_unknown_are_clear_errors(
    app: FastAPI, session: Session
) -> None:
    repo = Repository(session)
    repo.add_person("Anna Berg", 1, 2, None, None, T0)
    repo.add_person("Anna Sand", 3, 4, None, None, T0)
    session.flush()
    async with connect(app) as client:
        ambiguous = await client.call_tool("get_person", {"name": "anna"})
        unknown = await client.call_tool("get_person", {"name": "zed"})

    assert ambiguous.is_error is True
    assert "several people" in ambiguous.content[0].text  # type: ignore[union-attr]
    assert unknown.is_error is True
    assert "no person named" in unknown.content[0].text  # type: ignore[union-attr]


async def test_get_person_returns_nothing_in_guest_mode(app: FastAPI, session: Session) -> None:
    _mette_with_gift(session)
    save_manual(Repository(session), ManualGuest(True, T0 + timedelta(hours=8)), T0)
    session.flush()
    async with connect(app) as client:
        result = await client.call_tool("get_person", {"name": "Mette"})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        by_name = await http.get("/people", params={"name": "Mette"})
        by_id = await http.get("/people/1")

    assert result.is_error is False
    assert result.structured_content == {}
    assert by_name.status_code == 404
    assert by_id.status_code == 404
