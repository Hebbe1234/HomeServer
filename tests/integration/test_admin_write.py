import json
from typing import Any

import httpx
import pytest
import respx
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, text

from homeserver.core.config import Settings
from homeserver.main import create_app
from tests.integration.conftest import REPO_ROOT

GH = "https://api.github.com"
GUARD = "guard-secret"
HEADERS = {"X-Admin-Token": GUARD}
ISSUES = f"{GH}/repos/o/r/issues"


def _client(database_url: str, *, admin: bool = True, gh: bool = True) -> TestClient:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        github_repo="o/r",
        admin_token=GUARD if admin else None,  # type: ignore[arg-type]
        github_admin_token="ghp_x" if gh else None,  # type: ignore[arg-type]
        allowed_hosts="testserver",
    )
    return TestClient(create_app(settings))


def _issue(n: int, labels: list[str], state: str = "open") -> dict[str, Any]:
    return {
        "number": n,
        "title": f"Idea {n}",
        "state": state,
        "html_url": f"https://github.com/o/r/issues/{n}",
        "labels": [{"name": x} for x in labels],
    }


@pytest.fixture(autouse=True)
def clean_audit(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM admin_audit"))


def _audit_rows(engine: Engine) -> list[tuple[str, int, list[str]]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT action, issue_number, previous_labels FROM admin_audit ORDER BY id")
        )
        return [(r[0], r[1], r[2]) for r in rows]


class Board:
    """Mocks the GraphQL board calls and records the status option that was set."""

    def __init__(self, *, item: bool = True, fail: bool = False) -> None:
        self.item = item
        self.fail = fail
        self.options: list[str] = []
        self.added = 0
        self.route = respx.post(f"{GH}/graphql").mock(side_effect=self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        q = payload["query"]
        if self.fail:
            return httpx.Response(200, json={"errors": [{"message": "boom"}]})
        if "projectItems" in q:
            nodes = [{"id": "ITEM", "project": {"number": 7}}] if self.item else []
            return httpx.Response(
                200,
                json={
                    "data": {
                        "repository": {"issue": {"id": "NODE", "projectItems": {"nodes": nodes}}}
                    }
                },
            )
        if "addProjectV2ItemById" in q:
            self.added += 1
            return httpx.Response(
                200, json={"data": {"addProjectV2ItemById": {"item": {"id": "NEW"}}}}
            )
        self.options.append(payload["variables"]["o"])
        return httpx.Response(200, json={"data": {"updateProjectV2ItemFieldValue": {}}})


def _mock_get(n: int, labels: list[str], state: str = "open") -> respx.Route:
    return respx.get(f"{ISSUES}/{n}").mock(
        return_value=httpx.Response(200, json=_issue(n, labels, state))
    )


def _mock_put(n: int) -> respx.Route:
    def reply(request: httpx.Request) -> httpx.Response:
        names = json.loads(request.content)["labels"]
        return httpx.Response(200, json=[{"name": x} for x in names])

    return respx.put(f"{ISSUES}/{n}/labels").mock(side_effect=reply)


WRITES: list[tuple[str, str]] = [
    ("post", "/admin/ideas/1/auto-breakdown"),
    ("post", "/admin/ideas/1/approve"),
    ("post", "/admin/ideas/1/reject"),
    ("post", "/admin/ideas/1/park"),
    ("post", "/admin/ideas"),
    ("post", "/admin/tasks"),
    ("post", "/admin/tasks/1/cancel"),
    ("get", "/admin/tasks"),
    ("patch", "/admin/ideas/1"),
    ("post", "/admin/ideas/bulk"),
    ("post", "/admin/undo"),
    ("get", "/admin/audit"),
]


@pytest.mark.parametrize(("method", "path"), WRITES)
@respx.mock
def test_guard_on_every_write_route(database_url: str, method: str, path: str) -> None:
    body = {"title": "t", "numbers": [1], "action": "approve", "epic": True}

    def call(path: str, *, client: TestClient | None = None, **kw: Any) -> Any:
        return (client or _client(database_url)).request(method.upper(), path, **kw)

    assert call(path, json=body).status_code == 401
    assert call(path, json=body, headers={"X-Admin-Token": "bad"}).status_code == 401
    assert call(path, json=body, headers={"X-Admin-Token": ""}).status_code == 401
    for kw in ({"admin": False}, {"gh": False}):
        off = _client(database_url, **kw)
        assert call(path, client=off, json=body, headers=HEADERS).status_code == 404
    assert not respx.calls  # nothing reached GitHub


@respx.mock
def test_auto_breakdown_toggles_and_audits(database_url: str, engine: Engine) -> None:
    _mock_get(1, ["idea"])
    put = _mock_put(1)
    client = _client(database_url)
    r = client.post("/admin/ideas/1/auto-breakdown", headers=HEADERS)
    assert r.status_code == 200
    assert r.json()["labels"] == ["idea", "auto-breakdown"]
    assert json.loads(put.calls.last.request.content) == {"labels": ["idea", "auto-breakdown"]}
    assert _audit_rows(engine) == [("auto-breakdown", 1, ["idea"])]


@respx.mock
def test_auto_breakdown_off_and_forced(database_url: str) -> None:
    _mock_get(1, ["idea", "auto-breakdown"])
    _mock_put(1)
    client = _client(database_url)
    r = client.post("/admin/ideas/1/auto-breakdown", headers=HEADERS)
    assert r.json()["labels"] == ["idea"]
    r = client.post("/admin/ideas/1/auto-breakdown", headers=HEADERS, json={"enabled": True})
    assert r.json()["labels"] == ["idea", "auto-breakdown"]  # already on: unchanged


@respx.mock
def test_park_toggles_parked_label(database_url: str, engine: Engine) -> None:
    _mock_get(2, ["idea"])
    _mock_put(2)
    r = _client(database_url).post("/admin/ideas/2/park", headers=HEADERS)
    assert r.json()["labels"] == ["idea", "parked"]
    assert _audit_rows(engine)[-1] == ("park", 2, ["idea"])


@respx.mock
def test_approve_drops_agent_generated(database_url: str, engine: Engine) -> None:
    _mock_get(3, ["idea", "agent-generated"])
    _mock_put(3)
    r = _client(database_url).post("/admin/ideas/3/approve", headers=HEADERS)
    assert r.json()["labels"] == ["idea"]
    assert _audit_rows(engine) == [("approve", 3, ["idea", "agent-generated"])]


@respx.mock
def test_approve_with_reason_posts_the_comment(database_url: str) -> None:
    _mock_get(3, ["idea", "agent-generated"])
    _mock_put(3)
    comment = respx.post(f"{ISSUES}/3/comments").mock(return_value=httpx.Response(201, json={}))
    r = _client(database_url).post(
        "/admin/ideas/3/approve", headers=HEADERS, json={"comment": "reason: delight"}
    )
    assert r.status_code == 200 and r.json()["labels"] == ["idea"]
    assert json.loads(comment.calls.last.request.content) == {"body": "reason: delight"}


@respx.mock
def test_reject_closes_with_wontfix_comment_and_board_done(
    database_url: str, engine: Engine
) -> None:
    _mock_get(4, ["idea", "agent-generated"])
    put = _mock_put(4)
    comment = respx.post(f"{ISSUES}/4/comments").mock(return_value=httpx.Response(201, json={}))
    patch = respx.patch(f"{ISSUES}/4").mock(
        return_value=httpx.Response(200, json=_issue(4, ["idea"], "closed"))
    )
    board = Board()
    r = _client(database_url).post(
        "/admin/ideas/4/reject", headers=HEADERS, json={"comment": "not now"}
    )
    body = r.json()
    assert (r.status_code, body["state"], body["board_synced"]) == (200, "closed", True)
    # One PATCH carries labels, state and reason: no separate label PUT call.
    assert not put.called
    sent = json.loads(patch.calls.last.request.content)
    assert "wontfix" in sent["labels"] and sent["state"] == "closed"
    assert sent["state_reason"] == "not_planned"
    assert json.loads(comment.calls.last.request.content) == {"body": "not now"}
    assert board.options == ["98236657"]
    assert len(_audit_rows(engine)) == 1


@respx.mock
def test_reject_without_comment_skips_comment(database_url: str) -> None:
    _mock_get(4, ["idea"])
    comment = respx.post(f"{ISSUES}/4/comments").mock(return_value=httpx.Response(201, json={}))
    respx.patch(f"{ISSUES}/4").mock(return_value=httpx.Response(200, json=_issue(4, [], "closed")))
    Board()
    assert _client(database_url).post("/admin/ideas/4/reject", headers=HEADERS).status_code == 200
    assert not comment.called


@respx.mock
def test_reject_does_not_mark_board_done_when_close_fails(
    database_url: str, engine: Engine
) -> None:
    _mock_get(4, ["idea"])
    respx.patch(f"{ISSUES}/4").mock(return_value=httpx.Response(500))
    board = Board()
    r = _client(database_url).post("/admin/ideas/4/reject", headers=HEADERS)
    assert r.status_code == 502
    assert board.options == []
    assert _audit_rows(engine) == []


@respx.mock
def test_reject_board_failure_does_not_fail_the_reject(database_url: str, engine: Engine) -> None:
    _mock_get(4, ["idea"])
    respx.patch(f"{ISSUES}/4").mock(return_value=httpx.Response(200, json=_issue(4, [], "closed")))
    Board(fail=True)
    r = _client(database_url).post("/admin/ideas/4/reject", headers=HEADERS)
    # The board sync runs after the response, so it can no longer be reported here.
    assert r.status_code == 200 and r.json()["state"] == "closed"
    assert len(_audit_rows(engine)) == 1


@respx.mock
def test_reject_answers_before_the_board_sync_finishes(database_url: str) -> None:
    import asyncio
    import time

    _mock_get(4, ["idea"])
    respx.patch(f"{ISSUES}/4").mock(return_value=httpx.Response(200, json=_issue(4, [], "closed")))
    seen: dict[str, float] = {}

    async def slow_graphql(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.6)
        seen["graphql"] = time.monotonic()
        return httpx.Response(200, json={"errors": [{"message": "x"}]})

    respx.post(f"{GH}/graphql").mock(side_effect=slow_graphql)
    client = _client(database_url)
    started = time.monotonic()
    r = client.post("/admin/ideas/4/reject", headers=HEADERS)
    assert r.status_code == 200
    assert time.monotonic() - started < 1.5  # board lookup + write would be 1.2s on their own


@respx.mock
def test_reject_still_closes_when_the_comment_fails(database_url: str, engine: Engine) -> None:
    _mock_get(4, ["idea"])
    respx.post(f"{ISSUES}/4/comments").mock(return_value=httpx.Response(500))
    patch = respx.patch(f"{ISSUES}/4").mock(
        return_value=httpx.Response(200, json=_issue(4, [], "closed"))
    )
    Board()
    r = _client(database_url).post(
        "/admin/ideas/4/reject", headers=HEADERS, json={"comment": "why"}
    )
    assert r.status_code == 200 and patch.called
    assert len(_audit_rows(engine)) == 1


@respx.mock
def test_add_idea_creates_with_labels_and_board_todo(database_url: str, engine: Engine) -> None:
    create = respx.post(ISSUES).mock(
        return_value=httpx.Response(201, json=_issue(77, ["idea", "auto-breakdown"]))
    )
    board = Board(item=False)
    r = _client(database_url).post(
        "/admin/ideas",
        headers=HEADERS,
        json={"title": "New", "body": "b", "auto_breakdown": True},
    )
    assert r.status_code == 201
    assert r.json()["number"] == 77
    assert json.loads(create.calls.last.request.content) == {
        "title": "New",
        "body": "b",
        "labels": ["idea", "auto-breakdown"],
    }
    assert board.added == 1 and board.options == ["f75ad846"]
    assert _audit_rows(engine) == [("add", 77, [])]


@respx.mock
def test_add_idea_plain_and_validation(database_url: str) -> None:
    create = respx.post(ISSUES).mock(return_value=httpx.Response(201, json=_issue(78, ["idea"])))
    Board()
    client = _client(database_url)
    assert client.post("/admin/ideas", headers=HEADERS, json={"title": ""}).status_code == 422
    assert client.post("/admin/ideas", headers=HEADERS, json={"title": "x"}).status_code == 201
    assert json.loads(create.calls.last.request.content)["labels"] == ["idea"]


@respx.mock
def test_edit_title_body_and_flags(database_url: str, engine: Engine) -> None:
    _mock_get(5, ["idea", "needs-human"])
    put = _mock_put(5)
    patch = respx.patch(f"{ISSUES}/5").mock(return_value=httpx.Response(200, json=_issue(5, [])))
    r = _client(database_url).patch(
        "/admin/ideas/5",
        headers=HEADERS,
        json={"title": "T", "body": "B", "epic": True, "needs_human": False},
    )
    assert r.status_code == 200
    assert json.loads(put.calls.last.request.content)["labels"] == ["idea", "epic"]
    assert json.loads(patch.calls.last.request.content) == {"title": "T", "body": "B"}
    assert _audit_rows(engine) == [("edit", 5, ["idea", "needs-human"])]


@respx.mock
def test_edit_reply_carries_the_audit_id_and_undo_restores_labels_only(
    database_url: str, engine: Engine
) -> None:
    client = _client(database_url)
    get = _mock_get(5, ["idea", "needs-human"])
    put = _mock_put(5)
    patch = respx.patch(f"{ISSUES}/5").mock(return_value=httpx.Response(200, json=_issue(5, [])))
    edit = client.patch(
        "/admin/ideas/5",
        headers=HEADERS,
        json={"title": "T", "epic": True, "needs_human": False},
    )
    audit_id = edit.json()["audit_id"]
    assert isinstance(audit_id, int)
    get.mock(return_value=httpx.Response(200, json=_issue(5, ["idea", "epic"])))
    r = client.post("/admin/undo", headers=HEADERS, json={"audit_id": audit_id})
    assert r.status_code == 200
    assert (r.json()["action"], r.json()["undone_audit_id"]) == ("edit", audit_id)
    assert json.loads(put.calls.last.request.content)["labels"] == ["idea", "needs-human"]
    # the audit row keeps no title, so the new one stays
    assert patch.call_count == 1
    assert [a[0] for a in _audit_rows(engine)] == ["edit", "undo"]


@respx.mock
def test_edit_requires_a_change(database_url: str) -> None:
    assert (
        _client(database_url).patch("/admin/ideas/5", headers=HEADERS, json={}).status_code == 422
    )


@respx.mock
def test_bulk_reports_partial_failure_and_audits_only_successes(
    database_url: str, engine: Engine
) -> None:
    _mock_get(1, ["idea", "agent-generated"])
    _mock_put(1)
    respx.get(f"{ISSUES}/2").mock(return_value=httpx.Response(404, json={"message": "Not Found"}))
    _mock_get(3, ["idea", "agent-generated"])
    respx.put(f"{ISSUES}/3/labels").mock(return_value=httpx.Response(500))
    _mock_get(4, ["idea", "agent-generated"])
    _mock_put(4)
    r = _client(database_url).post(
        "/admin/ideas/bulk",
        headers=HEADERS,
        json={"numbers": [1, 2, 3, 4, 1], "action": "approve"},
    )
    assert r.status_code == 200
    body = r.json()
    assert [(x["number"], x["ok"]) for x in body["results"]] == [
        (1, True),
        (2, False),
        (3, False),
        (4, True),
    ]
    assert (body["succeeded"], body["failed"]) == (2, 2)
    assert "500" in body["results"][2]["error"] or body["results"][2]["error"]
    assert [row[1] for row in _audit_rows(engine)] == [1, 4]


@respx.mock
def test_bulk_runs_items_concurrently_and_audits_in_input_order(
    database_url: str, engine: Engine
) -> None:
    import time

    delay = 0.25
    numbers = [1, 2, 3, 4, 5, 6]

    async def slow_get(request: httpx.Request) -> httpx.Response:
        import asyncio

        await asyncio.sleep(delay)
        n = int(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, json=_issue(n, ["idea", "agent-generated"]))

    for n in numbers:
        respx.get(f"{ISSUES}/{n}").mock(side_effect=slow_get)
        _mock_put(n)
    started = time.monotonic()
    r = _client(database_url).post(
        "/admin/ideas/bulk",
        headers=HEADERS,
        json={"numbers": numbers, "action": "approve"},
    )
    elapsed = time.monotonic() - started
    assert r.status_code == 200 and r.json()["succeeded"] == 6
    assert [x["number"] for x in r.json()["results"]] == numbers
    assert [row[1] for row in _audit_rows(engine)] == numbers
    # Sequential would take 6 * 0.25 = 1.5s.
    assert elapsed < 1.1


@respx.mock
def test_bulk_validation(database_url: str) -> None:
    client = _client(database_url)
    assert (
        client.post(
            "/admin/ideas/bulk", headers=HEADERS, json={"numbers": [], "action": "approve"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/admin/ideas/bulk", headers=HEADERS, json={"numbers": [1], "action": "nuke"}
        ).status_code
        == 422
    )


@respx.mock
def test_failed_single_action_leaves_no_audit_row(database_url: str, engine: Engine) -> None:
    _mock_get(1, ["idea", "agent-generated"])
    respx.put(f"{ISSUES}/1/labels").mock(return_value=httpx.Response(403, json={"message": "x"}))
    r = _client(database_url).post("/admin/ideas/1/approve", headers=HEADERS)
    assert r.status_code == 502
    assert _audit_rows(engine) == []


@respx.mock
def test_rate_limit_maps_to_429(database_url: str) -> None:
    respx.get(f"{ISSUES}/1").mock(return_value=httpx.Response(429))
    assert _client(database_url).post("/admin/ideas/1/approve", headers=HEADERS).status_code == 429


@respx.mock
def test_undo_restores_previous_labels(database_url: str, engine: Engine) -> None:
    client = _client(database_url)
    get = _mock_get(3, ["idea", "agent-generated"])
    put = _mock_put(3)
    client.post("/admin/ideas/3/approve", headers=HEADERS)
    get.mock(return_value=httpx.Response(200, json=_issue(3, ["idea"])))
    r = client.post("/admin/undo", headers=HEADERS)
    assert r.status_code == 200
    assert r.json()["labels"] == ["idea", "agent-generated"]
    assert json.loads(put.calls.last.request.content)["labels"] == ["idea", "agent-generated"]
    assert [a[0] for a in _audit_rows(engine)] == ["approve", "undo"]
    # the undone row is not undone twice
    assert client.post("/admin/undo", headers=HEADERS).status_code == 404
    entries = client.get("/admin/audit", headers=HEADERS).json()["entries"]
    assert [(e["action"], e["undone"]) for e in entries] == [("undo", False), ("approve", True)]


@respx.mock
def test_action_replies_carry_the_audit_id(database_url: str) -> None:
    client = _client(database_url)
    _mock_get(3, ["idea", "agent-generated"])
    _mock_put(3)
    first = client.post("/admin/ideas/3/approve", headers=HEADERS).json()
    second = client.post(
        "/admin/ideas/3/auto-breakdown", headers=HEADERS, json={"enabled": True}
    ).json()
    assert isinstance(first["audit_id"], int) and second["audit_id"] > first["audit_id"]


@respx.mock
def test_undo_by_audit_id_reverts_exactly_that_row(database_url: str, engine: Engine) -> None:
    client = _client(database_url)
    get = _mock_get(3, ["idea", "agent-generated"])
    put = _mock_put(3)
    a1 = client.post("/admin/ideas/3/approve", headers=HEADERS).json()["audit_id"]
    get.mock(return_value=httpx.Response(200, json=_issue(3, ["idea"])))
    r = client.post("/admin/undo", headers=HEADERS, json={"audit_id": a1})
    assert r.status_code == 200 and r.json()["undone_audit_id"] == a1
    assert json.loads(put.calls.last.request.content)["labels"] == ["idea", "agent-generated"]
    assert [a[0] for a in _audit_rows(engine)] == ["approve", "undo"]


@respx.mock
def test_undo_by_audit_id_refuses_an_already_undone_row(database_url: str) -> None:
    client = _client(database_url)
    get = _mock_get(3, ["idea", "agent-generated"])
    _mock_put(3)
    a1 = client.post("/admin/ideas/3/approve", headers=HEADERS).json()["audit_id"]
    get.mock(return_value=httpx.Response(200, json=_issue(3, ["idea"])))
    assert client.post("/admin/undo", headers=HEADERS, json={"audit_id": a1}).status_code == 200
    assert client.post("/admin/undo", headers=HEADERS, json={"audit_id": a1}).status_code == 409


@respx.mock
def test_undo_by_audit_id_refuses_rows_that_are_not_undoable_or_unknown(database_url: str) -> None:
    client = _client(database_url)
    get = _mock_get(3, ["idea", "agent-generated"])
    _mock_put(3)
    a1 = client.post("/admin/ideas/3/approve", headers=HEADERS).json()["audit_id"]
    get.mock(return_value=httpx.Response(200, json=_issue(3, ["idea"])))
    undo_row = client.post("/admin/undo", headers=HEADERS, json={"audit_id": a1}).json()
    entries = client.get("/admin/audit", headers=HEADERS).json()["entries"]
    undo_id = next(e["id"] for e in entries if e["action"] == "undo")
    assert undo_row["undone_audit_id"] == a1
    assert (
        client.post("/admin/undo", headers=HEADERS, json={"audit_id": undo_id}).status_code == 409
    )
    assert client.post("/admin/undo", headers=HEADERS, json={"audit_id": 99999}).status_code == 404


@respx.mock
def test_undo_by_audit_id_refuses_when_the_issue_changed_since(
    database_url: str, engine: Engine
) -> None:
    client = _client(database_url)
    get = _mock_get(3, ["idea", "agent-generated"])
    put = _mock_put(3)
    a1 = client.post("/admin/ideas/3/approve", headers=HEADERS).json()["audit_id"]
    client.post("/admin/ideas/3/park", headers=HEADERS, json={"enabled": True})  # a later live row
    calls = len(put.calls)
    get.mock(return_value=httpx.Response(200, json=_issue(3, ["idea", "parked"])))
    r = client.post("/admin/undo", headers=HEADERS, json={"audit_id": a1})
    assert r.status_code == 409
    assert len(put.calls) == calls  # nothing was changed on GitHub


@respx.mock
def test_undo_without_a_body_still_undoes_the_latest_row(database_url: str) -> None:
    client = _client(database_url)
    get = _mock_get(3, ["idea", "agent-generated"])
    _mock_put(3)
    a1 = client.post("/admin/ideas/3/approve", headers=HEADERS).json()["audit_id"]
    get.mock(return_value=httpx.Response(200, json=_issue(3, ["idea"])))
    assert client.post("/admin/undo", headers=HEADERS).json()["undone_audit_id"] == a1


@respx.mock
def test_undo_reject_reopens_and_sets_board_todo(database_url: str) -> None:
    client = _client(database_url)
    get = _mock_get(4, ["idea", "agent-generated"])
    _mock_put(4)
    patch = respx.patch(f"{ISSUES}/4").mock(
        return_value=httpx.Response(200, json=_issue(4, [], "closed"))
    )
    board = Board()
    client.post("/admin/ideas/4/reject", headers=HEADERS)
    get.mock(return_value=httpx.Response(200, json=_issue(4, ["idea", "wontfix"], "closed")))
    r = client.post("/admin/undo", headers=HEADERS)
    assert r.status_code == 200 and r.json()["labels"] == ["idea", "agent-generated"]
    assert json.loads(patch.calls.last.request.content) == {"state": "open"}
    assert board.options == ["98236657", "f75ad846"]


@respx.mock
def test_undo_skips_add_and_handles_empty(database_url: str) -> None:
    client = _client(database_url)
    assert client.post("/admin/undo", headers=HEADERS).status_code == 404
    respx.post(ISSUES).mock(return_value=httpx.Response(201, json=_issue(9, ["idea"])))
    Board()
    client.post("/admin/ideas", headers=HEADERS, json={"title": "x"})
    assert client.post("/admin/undo", headers=HEADERS).status_code == 404


@respx.mock
def test_failed_undo_keeps_audit_consistent(database_url: str, engine: Engine) -> None:
    client = _client(database_url)
    get = _mock_get(3, ["idea", "agent-generated"])
    _mock_put(3)
    client.post("/admin/ideas/3/approve", headers=HEADERS)
    get.mock(return_value=httpx.Response(200, json=_issue(3, ["idea"])))
    respx.put(f"{ISSUES}/3/labels").mock(return_value=httpx.Response(500))
    assert client.post("/admin/undo", headers=HEADERS).status_code == 502
    assert [a[0] for a in _audit_rows(engine)] == ["approve"]
    assert client.get("/admin/audit", headers=HEADERS).json()["entries"][0]["undone"] is False


@pytest.fixture
def alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_migration_up_down(engine: Engine, alembic_config: Config) -> None:
    assert "admin_audit" in inspect(engine).get_table_names()
    try:
        command.downgrade(alembic_config, "0005")
        assert "admin_audit" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(alembic_config, "head")
    cols = {c["name"] for c in inspect(engine).get_columns("admin_audit")}
    assert {"at", "actor", "action", "issue_number", "previous_labels", "undone_at"} <= cols


@respx.mock
def test_add_task_labels_board_and_audit(database_url: str, engine: Engine) -> None:
    create = respx.post(ISSUES).mock(return_value=httpx.Response(201, json=_issue(80, ["feature"])))
    board = Board(item=False)
    r = _client(database_url).post(
        "/admin/tasks", headers=HEADERS, json={"title": "Do it", "body": "b"}
    )
    assert r.status_code == 201
    body = r.json()
    assert body == {
        "number": 80,
        "url": "https://github.com/o/r/issues/80",
        "labels": ["feature"],
        "board_synced": True,
    }
    assert json.loads(create.calls.last.request.content) == {
        "title": "Do it",
        "body": "b",
        "labels": ["feature"],
    }
    assert board.added == 1 and board.options == ["f75ad846"]
    assert _audit_rows(engine) == [("add-task", 80, [])]


@respx.mock
def test_add_task_needs_human_and_not_undoable(database_url: str) -> None:
    create = respx.post(ISSUES).mock(
        return_value=httpx.Response(201, json=_issue(81, ["feature", "needs-human"]))
    )
    Board()
    client = _client(database_url)
    r = client.post("/admin/tasks", headers=HEADERS, json={"title": "x", "needs_human": True})
    assert r.status_code == 201
    assert json.loads(create.calls.last.request.content)["labels"] == ["feature", "needs-human"]
    assert "idea" not in r.json()["labels"]
    assert client.post("/admin/undo", headers=HEADERS).status_code == 404


@respx.mock
def test_add_task_validation_and_github_errors(database_url: str, engine: Engine) -> None:
    client = _client(database_url)
    for bad in ({"title": ""}, {"title": "x" * 257}, {"title": "x", "body": "y" * 60001}, {}):
        assert client.post("/admin/tasks", headers=HEADERS, json=bad).status_code == 422
    assert not respx.calls
    respx.post(ISSUES).mock(return_value=httpx.Response(500))
    assert client.post("/admin/tasks", headers=HEADERS, json={"title": "x"}).status_code == 502
    respx.post(ISSUES).mock(return_value=httpx.Response(429))
    assert client.post("/admin/tasks", headers=HEADERS, json={"title": "x"}).status_code == 429
    assert _audit_rows(engine) == []


def _pull(n: int, body: str, ref: str = "x") -> dict[str, Any]:
    return {
        "number": n,
        "title": f"PR {n}",
        "body": body,
        "html_url": f"https://github.com/o/r/pull/{n}",
        "head": {"ref": ref},
    }


@respx.mock
def test_list_tasks_filters_and_derives_status(database_url: str) -> None:
    pr_issue = {**_issue(99, ["feature"]), "pull_request": {}}
    respx.get(ISSUES).mock(
        return_value=httpx.Response(
            200,
            json=[
                _issue(10, ["feature"]),
                _issue(11, ["idea"]),
                _issue(12, ["epic", "feature"]),
                _issue(13, ["feature", "needs-human"]),
                _issue(14, ["bug"]),
                _issue(15, ["chore"]),
                pr_issue,
            ],
        )
    )
    respx.get(f"{GH}/repos/o/r/pulls").mock(
        return_value=httpx.Response(
            200, json=[_pull(50, "Closes #14"), _pull(51, "", "issue-15-a")]
        )
    )
    nodes = [
        {"content": {"number": 13}, "fieldValueByName": {"optionId": "47fc9ee4"}},
        {"content": {"number": 10}, "fieldValueByName": {"optionId": "f75ad846"}},
        {"content": {}, "fieldValueByName": None},
    ]
    respx.post(f"{GH}/graphql").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": {"node": {"items": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}
            },
        )
    )
    r = _client(database_url).get("/admin/tasks", headers=HEADERS)
    assert r.status_code == 200
    got = [(t["number"], t["status"], t["needs_human"]) for t in r.json()["tasks"]]
    assert got == [
        (15, "in_review", False),
        (14, "in_review", False),
        (13, "working", True),
        (10, "queued", False),
    ]
    assert r.json()["tasks"][1]["pr_url"] == "https://github.com/o/r/pull/50"


@respx.mock
def test_list_tasks_survives_board_failure_and_maps_errors(database_url: str) -> None:
    respx.get(ISSUES).mock(return_value=httpx.Response(200, json=[_issue(10, ["feature"])]))
    respx.get(f"{GH}/repos/o/r/pulls").mock(return_value=httpx.Response(200, json=[]))
    respx.post(f"{GH}/graphql").mock(return_value=httpx.Response(500))
    client = _client(database_url)
    r = client.get("/admin/tasks", headers=HEADERS)
    assert r.status_code == 200 and r.json()["tasks"][0]["status"] == "queued"
    respx.get(ISSUES).mock(return_value=httpx.Response(500))
    assert client.get("/admin/tasks", headers=HEADERS).status_code == 502


def _mock_queue(*issues: dict[str, Any], pulls: list[dict[str, Any]] | None = None) -> None:
    respx.get(ISSUES).mock(return_value=httpx.Response(200, json=list(issues)))
    respx.get(f"{GH}/repos/o/r/pulls").mock(return_value=httpx.Response(200, json=pulls or []))


def _board_items(*in_progress: int) -> None:
    nodes = [
        {"content": {"number": n}, "fieldValueByName": {"optionId": "47fc9ee4"}}
        for n in in_progress
    ]
    respx.post(f"{GH}/graphql").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": {"node": {"items": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}
            },
        )
    )


@respx.mock
def test_cancel_queued_task_closes_comments_audits_and_undo_reopens(
    database_url: str, engine: Engine
) -> None:
    client = _client(database_url)
    _mock_queue(_issue(10, ["feature"]))
    get = _mock_get(10, ["feature"])
    patch = respx.patch(f"{ISSUES}/10").mock(
        return_value=httpx.Response(200, json=_issue(10, ["feature"], "closed"))
    )
    comment = respx.post(f"{ISSUES}/10/comments").mock(return_value=httpx.Response(201, json={}))
    _mock_put(10)
    # Board mock must answer both the in-progress listing and the status mutations.
    board = Board()
    respx.post(f"{GH}/graphql").mock(side_effect=_board_router(board))

    r = client.post("/admin/tasks/10/cancel", headers=HEADERS)
    assert r.status_code == 200
    assert (r.json()["action"], r.json()["state"]) == ("cancel", "closed")
    sent = json.loads(patch.calls.last.request.content)
    assert sent == {"state": "closed", "state_reason": "not_planned"}
    assert json.loads(comment.calls.last.request.content) == {
        "body": "Cancelled from the Backlog page"
    }
    assert board.options == ["98236657"]
    assert _audit_rows(engine) == [("cancel", 10, ["feature"])]

    get.mock(return_value=httpx.Response(200, json=_issue(10, ["feature"], "closed")))
    u = client.post("/admin/undo", headers=HEADERS)
    assert u.status_code == 200 and u.json()["number"] == 10
    assert json.loads(patch.calls.last.request.content) == {"state": "open"}
    assert board.options == ["98236657", "f75ad846"]


def _board_router(board: Board) -> Any:
    """Answer the in-progress listing (empty) and delegate everything else to `board`."""

    def handle(request: httpx.Request) -> httpx.Response:
        if "ProjectV2{items" in json.loads(request.content)["query"]:
            return httpx.Response(
                200,
                json={
                    "data": {"node": {"items": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}
                },
            )
        return board._handle(request)

    return handle


@respx.mock
def test_cancel_refuses_working_and_in_review_and_unknown(
    database_url: str, engine: Engine
) -> None:
    client = _client(database_url)
    _mock_queue(
        _issue(11, ["feature"]),
        _issue(12, ["feature"]),
        pulls=[_pull(50, "Closes #12")],
    )
    _board_items(11)
    patch = respx.patch(f"{ISSUES}/11").mock(return_value=httpx.Response(200, json={}))
    for n in (11, 12):
        r = client.post(f"/admin/tasks/{n}/cancel", headers=HEADERS)
        assert r.status_code == 409, n
    assert client.post("/admin/tasks/99/cancel", headers=HEADERS).status_code == 404
    assert not patch.called
    assert _audit_rows(engine) == []


@respx.mock
def test_cancel_github_failure_leaves_no_audit(database_url: str, engine: Engine) -> None:
    client = _client(database_url)
    _mock_queue(_issue(10, ["feature"]))
    respx.post(f"{GH}/graphql").mock(return_value=httpx.Response(500))
    _mock_get(10, ["feature"])
    respx.post(f"{ISSUES}/10/comments").mock(return_value=httpx.Response(201, json={}))
    respx.patch(f"{ISSUES}/10").mock(return_value=httpx.Response(500))
    assert client.post("/admin/tasks/10/cancel", headers=HEADERS).status_code == 502
    assert _audit_rows(engine) == []
