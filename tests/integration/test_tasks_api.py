import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0 + timedelta(minutes=5))


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        todoist_token=SecretStr("tok"),
    )
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


def _store(session: Session, observed_at: datetime, tasks: list[dict[str, object]]) -> None:
    repo = Repository(session)
    repo.upsert_record(
        Record("todoist", "task_snapshot", observed_at.isoformat(), {"tasks": tasks}, observed_at)
    )
    session.flush()


def _task(task_id: str, due: str | None, priority: int) -> dict[str, object]:
    return {
        "id": task_id,
        "content": f"task {task_id}",
        "due": due,
        "priority": priority,
        "project_id": "p",
    }


async def get_tasks(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/tasks")


async def test_tasks_404_when_empty(app: FastAPI) -> None:
    response = await get_tasks(app)

    assert response.status_code == 404
    assert response.json() == {"detail": "no task data yet"}


async def test_tasks_fresh_snapshot_with_as_of(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_task("1", "2026-11-23", 2)])

    response = await get_tasks(app)

    assert response.status_code == 200
    assert response.json() == {
        "tasks": [
            {
                "id": "1",
                "content": "task 1",
                "due": "2026-11-23",
                "priority": 2,
                "project_id": "p",
                "labels": [],
            }
        ],
        "as_of": "2026-11-22T10:00:00Z",
        "stale": False,
    }


async def test_tasks_latest_snapshot_wins(app: FastAPI, session: Session) -> None:
    _store(session, T0 - timedelta(minutes=15), [_task("old", None, 1)])
    _store(session, T0, [_task("new", None, 1)])

    body = (await get_tasks(app)).json()

    assert [t["id"] for t in body["tasks"]] == ["new"]


async def test_tasks_stale_after_max_age(app: FastAPI, session: Session, clock: FixedClock) -> None:
    _store(session, T0, [_task("1", None, 1)])
    clock.advance(timedelta(minutes=41))  # 46 minutes after as_of, limit is 45

    assert (await get_tasks(app)).json()["stale"] is True


async def test_tasks_ordered_by_due_then_priority(app: FastAPI, session: Session) -> None:
    _store(
        session,
        T0,
        [_task("nodue", None, 4), _task("b", "2026-11-24", 1), _task("a", "2026-11-23", 1)],
    )

    body = (await get_tasks(app)).json()

    assert [t["id"] for t in body["tasks"]] == ["a", "b", "nodue"]


# --- POST /tasks/{id}/complete ----------------------------------------------------------------

CLOSE = "https://api.todoist.com/api/v1/tasks/{}/close"


def _open_task(task_id: str, content: str = "Buy milk") -> dict[str, object]:
    return {
        "id": task_id,
        "content": content,
        "due": "2026-11-23",
        "priority": 1,
        "project_id": "p",
    }


async def complete(app: FastAPI, task_id: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post(f"/tasks/{task_id}/complete")


async def listed(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/tasks")


async def test_complete_closes_in_todoist_and_drops_the_task_from_the_snapshot(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [_open_task("1"), _open_task("2", "Call mum")])

    with respx.mock:
        route = respx.post(CLOSE.format("1")).respond(204)
        response = await complete(app, "1")

    assert response.status_code == 200
    assert response.json() == {"id": "1", "completed": True}
    assert route.call_count == 1
    body = (await listed(app)).json()
    assert [t["id"] for t in body["tasks"]] == ["2"]
    # the snapshot keeps its own age: completing a task does not make the data look fresher
    assert body["as_of"] == "2026-11-22T10:00:00Z"


async def test_complete_twice_is_a_404_the_second_time(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        respx.post(CLOSE.format("1")).respond(204)
        first = await complete(app, "1")
        second = await complete(app, "1")

    assert first.status_code == 200
    assert second.status_code == 404


async def test_complete_unknown_task_is_404_and_calls_nothing(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"https://api\.todoist\.com/.*").respond(204)
        response = await complete(app, "999")

    assert response.status_code == 404
    assert route.call_count == 0
    assert [t["id"] for t in (await listed(app)).json()["tasks"]] == ["1"]


async def test_complete_without_any_snapshot_is_404(app: FastAPI) -> None:
    assert (await complete(app, "1")).status_code == 404


async def test_complete_when_todoist_already_closed_it_still_removes_it(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        respx.post(CLOSE.format("1")).respond(404)
        response = await complete(app, "1")

    assert response.status_code == 200
    assert (await listed(app)).json()["tasks"] == []


async def test_complete_when_todoist_fails_is_502_and_keeps_the_task(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        respx.post(CLOSE.format("1")).respond(500, text="tok")
        response = await complete(app, "1")

    assert response.status_code == 502
    assert "tok" not in response.text.replace("todoist", "")
    assert [t["id"] for t in (await listed(app)).json()["tasks"]] == ["1"]


async def test_complete_without_a_todoist_token_is_503(
    database_url: str, session: Session, clock: FixedClock
) -> None:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=clock)
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    _store(session, T0, [_open_task("1")])

    response = await complete(app, "1")

    assert response.status_code == 503
    app.state.engine.dispose()


async def test_complete_only_accepts_post(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        assert (await client.get("/tasks/1/complete")).status_code == 405


async def test_tasks_still_lists_hidden_tasks_with_their_labels(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [{**_task("1", "2026-11-23", 1), "labels": ["gemt", "home"]}])

    body = (await get_tasks(app)).json()

    assert [(t["id"], t["labels"]) for t in body["tasks"]] == [("1", ["gemt", "home"])]


def _completion_records(session: Session) -> list[Record]:
    return Repository(session).list_records("todoist", "task_completed")


async def test_complete_records_one_task_completed_event(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    task = _open_task("1") | {"labels": ["home"]}
    _store(session, T0, [task, _open_task("2")])

    with respx.mock:
        respx.post(CLOSE.format("1")).respond(204)
        response = await complete(app, "1")

    assert response.status_code == 200
    now = clock.now()
    [record] = _completion_records(session)
    assert record.external_id == f"1@{now.isoformat()}"
    assert record.observed_at == now
    assert record.payload == {
        "id": "1",
        "content": "Buy milk",
        "project_id": "p",
        "labels": ["home"],
    }


async def test_complete_records_nothing_when_todoist_fails(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        respx.post(CLOSE.format("1")).respond(500)
        response = await complete(app, "1")

    assert response.status_code == 502
    assert _completion_records(session) == []


async def test_complete_records_only_the_id_when_task_missing_from_snapshot(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The hub's task view says the task exists, but the stored snapshot has no copy of it.
    view = SimpleNamespace(tasks=[SimpleNamespace(id="1")])
    monkeypatch.setattr("homeserver.api.tasks.get_tasks", lambda *_: view)

    with respx.mock:
        respx.post(CLOSE.format("1")).respond(204)
        response = await complete(app, "1")

    assert response.status_code == 200
    [record] = _completion_records(session)
    assert record.payload == {"id": "1"}


async def _get_history(app: FastAPI, query: str = "") -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(f"/tasks/history{query}")


async def test_history_counts_per_day_without_task_content(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    repo = Repository(session)
    at = clock.now() - timedelta(hours=1)
    payload = {"id": "1", "content": "secret", "project_id": "p", "labels": ["gemt"]}
    repo.upsert_record(Record("todoist", "task_completed", f"1@{at.isoformat()}", payload, at))
    session.flush()

    response = await _get_history(app, "?days=2")

    assert response.status_code == 200
    assert response.json() == [
        {"day": "2026-11-22", "count": 1, "by_project": {"p": 1}},
        {"day": "2026-11-21", "count": 0, "by_project": {}},
    ]
    assert "secret" not in response.text


async def test_history_defaults_to_30_days(app: FastAPI) -> None:
    assert len((await _get_history(app)).json()) == 30


@pytest.mark.parametrize("days", ["0", "366", "x"])
async def test_history_rejects_bad_days(app: FastAPI, days: str) -> None:
    assert (await _get_history(app, f"?days={days}")).status_code == 422


def _drift_history(session: Session, dues: list[str], **extra: object) -> None:
    for n, due in enumerate(dues):
        at = T0 - timedelta(days=len(dues) - n)
        _store(session, at, [{**_task("1", due, 1), **extra}])


async def get_graveyard(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/tasks/graveyard")


async def test_graveyard_404_when_empty(app: FastAPI) -> None:
    assert (await get_graveyard(app)).status_code == 404


async def test_graveyard_lists_task_postponed_three_times(app: FastAPI, session: Session) -> None:
    _drift_history(session, ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04"])

    body = (await get_graveyard(app)).json()

    assert [(t["id"], t["postponements"]) for t in body["tasks"]] == [("1", 3)]
    assert body["by_project"] == [{"key": "p", "tasks": 1, "postponements": 3, "rate": 3.0}]
    assert body["threshold"] == 3


async def test_graveyard_skips_two_moves_and_recurring(app: FastAPI, session: Session) -> None:
    _drift_history(session, ["2026-11-01", "2026-11-02", "2026-11-03"])
    assert (await get_graveyard(app)).json()["tasks"] == []

    _drift_history(session, ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04"])
    _drift_history(
        session, ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04"], recurring=True
    )
    assert (await get_graveyard(app)).json()["tasks"] == []


# --- POST /tasks/{id}/bury ----------------------------------------------------------------------

UPDATE = "https://api.todoist.com/api/v1/tasks/{}"


async def bury(app: FastAPI, task_id: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post(f"/tasks/{task_id}/bury")


async def test_bury_adds_the_hidden_label_keeping_the_others(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [{**_open_task("1"), "labels": ["home"]}, _open_task("2")])

    with respx.mock:
        route = respx.post(UPDATE.format("1")).respond(200, json={})
        response = await bury(app, "1")

    assert response.status_code == 200
    assert response.json() == {"id": "1", "buried": True}
    assert json.loads(route.calls[0].request.content) == {"labels": ["home", "gemt"]}
    assert route.calls[0].request.headers["authorization"] == "Bearer tok"
    tasks = {t["id"]: t["labels"] for t in (await listed(app)).json()["tasks"]}
    assert tasks == {"1": ["home", "gemt"], "2": []}


async def test_bury_twice_does_not_call_todoist_again(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        route = respx.post(UPDATE.format("1")).respond(200, json={})
        await bury(app, "1")
        second = await bury(app, "1")

    assert second.status_code == 200
    assert route.call_count == 1


async def test_bury_unknown_task_is_404_and_calls_nothing(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"https://api\.todoist\.com/.*").respond(200)
        response = await bury(app, "999")

    assert response.status_code == 404
    assert route.call_count == 0


async def test_bury_todoist_failure_is_502_and_changes_nothing(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        respx.post(UPDATE.format("1")).respond(500, text="tok")
        response = await bury(app, "1")

    assert response.status_code == 502
    assert "tok" not in response.text
    assert (await listed(app)).json()["tasks"][0]["labels"] == []


async def test_graveyard_leaves_out_buried_tasks(app: FastAPI, session: Session) -> None:
    for n, day in enumerate(("2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04")):
        task = {**_open_task("1"), "due": day}
        _store(session, T0 - timedelta(days=10 - n), [task])
    _store(session, T0, [{**_open_task("1"), "due": "2026-11-05"}])

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        before = (await client.get("/tasks/graveyard")).json()
        with respx.mock:
            respx.post(UPDATE.format("1")).respond(200, json={})
            await client.post("/tasks/1/bury")
        after = (await client.get("/tasks/graveyard")).json()

    assert [t["id"] for t in before["tasks"]] == ["1"]
    assert after["tasks"] == []


# --- POST /tasks/{id}/reschedule ----------------------------------------------------------------


async def reschedule(app: FastAPI, task_id: str, due: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post(f"/tasks/{task_id}/reschedule", json={"due": due})


def _actions(session: Session) -> list[dict[str, object]]:
    records = Repository(session).list_records("todoist", "triage_action")
    return [r.payload for r in sorted(records, key=lambda r: r.observed_at)]


async def test_reschedule_updates_todoist_snapshot_and_logs(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    _store(session, T0, [_open_task("1"), _open_task("2")])

    with respx.mock:
        route = respx.post(UPDATE.format("1")).respond(200, json={})
        response = await reschedule(app, "1", "2026-12-05")

    assert response.status_code == 200
    assert response.json() == {"id": "1", "due": "2026-12-05", "previous_due": "2026-11-23"}
    assert json.loads(route.calls[0].request.content) == {"due_date": "2026-12-05"}
    tasks = {t["id"]: t["due"] for t in (await listed(app)).json()["tasks"]}
    assert tasks == {"1": "2026-12-05", "2": "2026-11-23"}
    assert (await listed(app)).json()["as_of"].startswith("2026-11-22T10:00:00")
    assert _actions(session) == [
        {"task_id": "1", "action": "reschedule", "from": "2026-11-23", "to": "2026-12-05"}
    ]


async def test_reschedule_undo_round_trip(
    app: FastAPI, session: Session, clock: FixedClock
) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        respx.post(UPDATE.format("1")).respond(200, json={})
        first = await reschedule(app, "1", "2026-12-05")
        clock.advance(timedelta(minutes=1))
        undo = await reschedule(app, "1", first.json()["previous_due"])

    assert undo.json()["due"] == "2026-11-23"
    assert undo.json()["previous_due"] == "2026-12-05"
    tasks = {t["id"]: t["due"] for t in (await listed(app)).json()["tasks"]}
    assert tasks == {"1": "2026-11-23"}
    assert [a["to"] for a in _actions(session)] == ["2026-12-05", "2026-11-23"]


async def test_reschedule_unknown_task_is_404_and_calls_nothing(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"https://api\.todoist\.com/.*").respond(200)
        response = await reschedule(app, "999", "2026-12-05")

    assert response.status_code == 404
    assert route.call_count == 0
    assert _actions(session) == []


async def test_reschedule_without_token_is_503(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])
    app.state.settings = app.state.settings.model_copy(update={"todoist_token": None})

    assert (await reschedule(app, "1", "2026-12-05")).status_code == 503


async def test_reschedule_todoist_failure_is_502_and_changes_nothing(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        respx.post(UPDATE.format("1")).respond(500, text="tok")
        response = await reschedule(app, "1", "2026-12-05")

    assert response.status_code == 502
    assert "tok" not in response.text
    tasks = {t["id"]: t["due"] for t in (await listed(app)).json()["tasks"]}
    assert tasks == {"1": "2026-11-23"}
    assert _actions(session) == []


@pytest.mark.parametrize("due", ["tomorrow", "2026-13-01", "2026-12-05T10:00:00", ""])
async def test_reschedule_bad_date_is_422(app: FastAPI, session: Session, due: str) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"https://api\.todoist\.com/.*").respond(200)
        response = await reschedule(app, "1", due)

    assert response.status_code == 422
    assert route.call_count == 0


async def test_reschedule_recurring_task_is_409(app: FastAPI, session: Session) -> None:
    _store(session, T0, [{**_open_task("1"), "recurring": True}])

    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"https://api\.todoist\.com/.*").respond(200)
        response = await reschedule(app, "1", "2026-12-05")

    assert response.status_code == 409
    assert "recurring" in response.json()["detail"]
    assert route.call_count == 0


async def test_triage_source_logs_complete_and_bury(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1"), _open_task("2"), _open_task("3")])
    transport = httpx.ASGITransport(app=app)

    with respx.mock:
        respx.post(UPDATE.format("1")).respond(200, json={})
        respx.post(UPDATE.format("2") + "/close").respond(204)
        respx.post(UPDATE.format("3")).respond(200, json={})
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            await client.post("/tasks/1/bury", params={"source": "triage"})
            await client.post("/tasks/2/complete", params={"source": "triage"})
            await client.post("/tasks/3/bury")  # no source: not logged

    actions = _actions(session)
    assert {(a["task_id"], a["action"]) for a in actions} == {("1", "bury"), ("2", "complete")}
    assert all(a["from"] == "2026-11-23" for a in actions)
    assert all(a["to"] is None for a in actions)


async def test_triage_404_when_empty(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/tasks/triage")

    assert response.status_code == 404


async def test_triage_shape(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_task("1", "2026-11-21", 2), _task("2", "2026-11-30", 1)])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/tasks/triage")

    assert response.status_code == 200
    body = response.json()
    assert [t["id"] for t in body["tasks"]] == ["1"]
    assert body["tasks"][0]["suggested"] == "2026-11-23"
    assert body["shortcuts"] == {
        "tomorrow": "2026-11-23",
        "weekend": "2026-11-28",
        "next_week": "2026-11-23",
    }
    assert len(body["load"]) == 7
    assert body["load"][0] == {"day": "2026-11-23", "event_hours": 0.0, "task_count": 0}
    assert body["stale"] is False


async def test_triage_exposes_trigger_time_and_tomorrow_first(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [_task("1", "2026-11-21", 2)])
    Repository(session).upsert_record(
        Record(
            "gcal",
            "event_snapshot",
            "e",
            {
                "events": [
                    {
                        "id": "a",
                        "summary": "Dentist",
                        "start": "2026-11-23T08:15:00+01:00",
                        "end": "2026-11-23T09:00:00+01:00",
                        "all_day": False,
                    }
                ]
            },
            T0,
        )
    )
    session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        body = (await client.get("/tasks/triage")).json()

    assert body["trigger_time"] == "16:30"
    assert body["tomorrow_first"] == {"summary": "Dentist", "start": "08:15"}


# --- postponements on the triage and Day payloads ------------------------------------------------


async def test_triage_and_today_carry_postponements(app: FastAPI, session: Session) -> None:
    _drift_history(session, ["2026-11-20", "2026-11-21", "2026-11-22"])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        triage = (await client.get("/tasks/triage")).json()
        today = (await client.get("/today", params={"date": "2026-11-22"})).json()

    assert [(t["id"], t["postponements"]) for t in triage["tasks"]] == [("1", 2)]
    assert [(i["id"], i["postponements"]) for i in today["items"] if i["kind"] == "task"] == [
        ("1", 2)
    ]


async def test_postponements_is_zero_for_an_unmoved_task(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_task("1", "2026-11-21", 2)])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        triage = (await client.get("/tasks/triage")).json()

    assert triage["tasks"][0]["postponements"] == 0


# --- POST /tasks/{id}/stop ----------------------------------------------------------------------

CREATE = "https://api.todoist.com/api/v1/tasks"


async def stop(app: FastAPI, task_id: str, action: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post(f"/tasks/{task_id}/stop", json={"action": action})


def _stop_actions(session: Session) -> list[tuple[str, str]]:
    records = Repository(session).list_records("todoist", "triage_action")
    return [(r.payload["task_id"], r.payload["action"]) for r in records]


async def test_stop_shrink_creates_a_first_step_task(app: FastAPI, session: Session) -> None:
    _store(session, T0, [{**_open_task("1", "Skriv rapport"), "labels": ["work"]}])

    with respx.mock:
        route = respx.post(CREATE).respond(200, json={"id": "77"})
        response = await stop(app, "1", "shrink")

    assert response.status_code == 200
    assert response.json() == {"id": "1", "action": "shrink", "new_task_id": "77"}
    assert json.loads(route.calls[0].request.content) == {
        "content": "Første skridt: Skriv rapport",
        "labels": ["lille-skridt"],
        "due_date": "2026-11-22",
        "project_id": "p",
        "duration": 10,
        "duration_unit": "minute",
    }
    assert _stop_actions(session) == [("1", "shrink")]


async def test_stop_drop_adds_the_hidden_label_once(app: FastAPI, session: Session) -> None:
    _store(session, T0, [{**_open_task("1"), "labels": ["home"]}])

    with respx.mock:
        route = respx.post(UPDATE.format("1")).respond(200, json={})
        first = await stop(app, "1", "drop")
        second = await stop(app, "1", "drop")

    assert first.json() == {"id": "1", "action": "drop", "new_task_id": None}
    assert second.status_code == 200
    assert route.call_count == 1
    assert json.loads(route.calls[0].request.content) == {"labels": ["home", "gemt"]}
    assert _stop_actions(session) == [("1", "drop")]  # frozen clock: same key


async def test_stop_wait_adds_waiting_and_hidden_labels_once(
    app: FastAPI, session: Session
) -> None:
    _store(session, T0, [{**_open_task("1"), "labels": ["home"]}])

    with respx.mock:
        route = respx.post(UPDATE.format("1")).respond(200, json={})
        await stop(app, "1", "wait")
        again = await stop(app, "1", "wait")

    assert again.status_code == 200
    assert route.call_count == 1
    assert json.loads(route.calls[0].request.content) == {"labels": ["home", "venter", "gemt"]}
    assert _stop_actions(session) == [("1", "wait")]  # frozen clock: same key
    assert (await listed(app)).json()["tasks"][0]["labels"] == ["home", "venter", "gemt"]


async def test_stop_anyway_only_logs(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock(assert_all_called=False) as mock:
        route = mock.route(url__regex=r"https://api\.todoist\.com/.*").respond(200, json={})
        response = await stop(app, "1", "anyway")

    assert response.status_code == 200
    assert route.call_count == 0
    assert _stop_actions(session) == [("1", "move_anyway")]


async def test_stop_unknown_action_is_422(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])

    assert (await stop(app, "1", "nope")).status_code == 422


async def test_stop_missing_task_is_404(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])

    response = await stop(app, "999", "drop")

    assert response.status_code == 404
    assert response.json() == {"detail": "unknown task"}


async def test_stop_recurring_task_is_409(app: FastAPI, session: Session) -> None:
    _store(session, T0, [{**_open_task("1"), "recurring": True}])

    response = await stop(app, "1", "shrink")

    assert response.status_code == 409
    assert "recurring" in response.json()["detail"]


async def test_stop_todoist_failure_is_502_and_logs_nothing(app: FastAPI, session: Session) -> None:
    _store(session, T0, [_open_task("1")])

    with respx.mock:
        respx.post(CREATE).respond(500, text="tok")
        response = await stop(app, "1", "shrink")

    assert response.status_code == 502
    assert _stop_actions(session) == []
