from datetime import UTC, datetime

import httpx
import pytest
import respx
from pydantic import SecretStr

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.todoist.client import TodoistFetchError
from homeserver.sources.todoist.source import TodoistSource

URL = "https://api.todoist.com/api/v1/tasks"
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


async def test_fetch_returns_one_snapshot_record() -> None:
    source = TodoistSource("tok", 15, 45, now=lambda: NOW)
    body = {
        "results": [
            {"id": "1", "content": "A", "priority": 2, "project_id": "p", "due": None},
            {
                "id": "2",
                "content": "B",
                "priority": 4,
                "project_id": "p",
                "due": {"date": "2026-11-23"},
                "duration": {"amount": 25, "unit": "minute"},
            },
        ]
    }
    with respx.mock:
        respx.get(URL).respond(json=body)
        records = await source.fetch()

    assert len(records) == 1
    record = records[0]
    assert (record.source, record.kind) == ("todoist", "task_snapshot")
    assert record.external_id == NOW.isoformat()
    assert record.observed_at == NOW
    assert record.payload["tasks"] == [
        {
            "id": "1",
            "content": "A",
            "due": None,
            "priority": 2,
            "project_id": "p",
            "labels": [],
            "recurring": False,
            "duration_minutes": None,
        },
        {
            "id": "2",
            "content": "B",
            "due": "2026-11-23",
            "priority": 4,
            "project_id": "p",
            "labels": [],
            "recurring": False,
            "duration_minutes": 25,
        },
    ]


async def test_empty_task_list_still_yields_a_snapshot() -> None:
    source = TodoistSource("tok", 15, 45, now=lambda: NOW)
    with respx.mock:
        respx.get(URL).respond(json={"results": []})
        records = await source.fetch()
    assert records[0].payload == {"tasks": []}


def test_source_attributes() -> None:
    source = TodoistSource("tok", 10, 30)
    assert (source.name, source.interval_minutes, source.max_age_minutes) == ("todoist", 10, 30)


def test_registry_without_token_has_no_todoist() -> None:
    names = [s.name for s in default_registry(_settings()).all()]
    assert names == [
        "weather",
        "weather_forecast",
        "electricity",
        "fuel",
        "space_weather",
        "fjord",
        "nature",
        "arr",
        "whats_on",
        "meter",
        "checkin",
        "server",
        "squeeze",
    ]


def test_registry_with_token_registers_todoist() -> None:
    registry = default_registry(
        _settings(
            todoist_token=SecretStr("tok"),
            todoist_interval_minutes=5,
            todoist_max_age_minutes=20,
        )
    )
    todoist = [s for s in registry.all() if s.name == "todoist"]
    assert len(todoist) == 1
    assert (todoist[0].interval_minutes, todoist[0].max_age_minutes) == (5, 20)


async def test_fetch_error_does_not_contain_token() -> None:
    source = TodoistSource("tok-secret", 15, 45)
    with respx.mock:
        respx.get(URL).mock(side_effect=httpx.ConnectError("x tok-secret"))
        with pytest.raises(TodoistFetchError) as info:
            await source.fetch()
    assert "tok-secret" not in str(info.value)


def test_empty_token_counts_as_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    # compose passes HOMESERVER_TODOIST_TOKEN="" when it is unset in .env
    monkeypatch.setenv("HOMESERVER_TODOIST_TOKEN", "")
    names = [s.name for s in default_registry(_settings()).all()]
    assert names == [
        "weather",
        "weather_forecast",
        "electricity",
        "fuel",
        "space_weather",
        "fjord",
        "nature",
        "arr",
        "whats_on",
        "meter",
        "checkin",
        "server",
        "squeeze",
    ]


async def test_snapshot_payload_carries_each_tasks_labels() -> None:
    with respx.mock:
        respx.get("https://api.todoist.com/api/v1/tasks").respond(
            json={
                "results": [
                    {
                        "id": "1",
                        "content": "Stop",
                        "priority": 1,
                        "project_id": "p",
                        "labels": ["gemt"],
                    }
                ],
                "next_cursor": None,
            }
        )
        records = await TodoistSource("tok", 15, 45).fetch()

    assert records[0].payload["tasks"][0]["labels"] == ["gemt"]


async def test_snapshot_marks_tasks_with_a_description_without_storing_it() -> None:
    source = TodoistSource("tok", 15, 45, now=lambda: NOW)
    body = {
        "results": [
            {"id": "1", "content": "A", "priority": 1, "project_id": "p", "description": "secret"},
            {"id": "2", "content": "B", "priority": 1, "project_id": "p", "description": " "},
        ]
    }
    with respx.mock:
        respx.get(URL).respond(json=body)
        records = await source.fetch()
    first, second = records[0].payload["tasks"]
    assert first["has_description"] is True and "description" not in first
    assert "has_description" not in second
