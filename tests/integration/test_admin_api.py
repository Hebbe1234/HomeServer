import logging

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from homeserver.core.config import Settings
from homeserver.main import create_app

GH_TOKEN = "ghp_admin_secret"  # noqa: S105 - synthetic
GUARD = "guard-secret"
HEADERS = {"X-Admin-Token": GUARD}


def _issue(n: int, labels: list[str], body: str = "", state: str = "open") -> dict[str, object]:
    return {
        "number": n,
        "title": f"Idea {n}",
        "body": body,
        "state": state,
        "html_url": f"https://github.com/o/r/issues/{n}",
        "labels": [{"name": name} for name in labels],
    }


def _client(database_url: str, *, admin: bool = True, gh: bool = True) -> TestClient:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        github_repo="o/r",
        admin_token=GUARD if admin else None,  # type: ignore[arg-type]
        github_admin_token=GH_TOKEN if gh else None,  # type: ignore[arg-type]
        allowed_hosts="testserver",
    )
    return TestClient(create_app(settings))


@pytest.fixture
def ideas_route() -> respx.Route:
    return respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(
            200,
            json=[
                _issue(1, ["idea", "agent-generated"]),
                _issue(2, ["idea", "epic", "auto-breakdown"], body="- [ ] #3\n- [ ] #4"),
                _issue(5, ["idea", "needs-human"]),
                _issue(6, ["idea", "agent-generated", "needs-human"]),
            ],
        )
    )


@pytest.mark.parametrize("kwargs", [{"admin": False}, {"gh": False}, {"admin": False, "gh": False}])
def test_disabled_when_unconfigured(database_url: str, kwargs: dict[str, bool]) -> None:
    client = _client(database_url, **kwargs)
    assert client.get("/admin/ideas", headers=HEADERS).status_code == 404
    assert client.get("/admin/inbox/count", headers=HEADERS).status_code == 404


def test_guard_rejects_missing_and_wrong_token(database_url: str) -> None:
    client = _client(database_url)
    assert client.get("/admin/ideas").status_code == 401
    assert client.get("/admin/ideas", headers={"X-Admin-Token": "nope"}).status_code == 401
    assert client.get("/admin/inbox/count").status_code == 401
    assert client.get("/admin/ideas/2/children").status_code == 401


@respx.mock
def test_list_and_filters(database_url: str, ideas_route: respx.Route) -> None:
    client = _client(database_url)
    body = client.get("/admin/ideas", headers=HEADERS).json()
    assert [i["number"] for i in body["ideas"]] == [1, 2, 5, 6]
    first = body["ideas"][0]
    assert first["origin"] == "agent" and first["status"] == "inbox"
    assert {"created_at", "excerpt", "theme", "papercut"} <= set(first)
    assert ideas_route.calls.last.request.headers["authorization"] == f"Bearer {GH_TOKEN}"

    def numbers(query: str) -> list[int]:
        r = client.get(f"/admin/ideas?{query}", headers=HEADERS)
        assert r.status_code == 200
        return [i["number"] for i in r.json()["ideas"]]

    assert numbers("origin=agent") == [1, 6]
    assert numbers("origin=owner") == [2, 5]
    assert numbers("epic=true") == [2]
    assert numbers("needs_human=true") == [5, 6]
    assert numbers("status=breakdown") == [2]
    assert numbers("origin=agent&needs_human=true") == [6]


@respx.mock
def test_inbox_count(database_url: str, ideas_route: respx.Route) -> None:
    client = _client(database_url)
    assert client.get("/admin/inbox/count", headers=HEADERS).json() == {"count": 2}


@respx.mock
def test_children_progress(database_url: str) -> None:
    respx.get("https://api.github.com/repos/o/r/issues/2").mock(
        return_value=httpx.Response(
            200, json=_issue(2, ["idea", "epic"], body="- [ ] #3\n- [ ] #4")
        )
    )
    respx.get("https://api.github.com/repos/o/r/issues/3").mock(
        return_value=httpx.Response(200, json=_issue(3, [], state="closed"))
    )
    respx.get("https://api.github.com/repos/o/r/issues/4").mock(
        return_value=httpx.Response(200, json=_issue(4, []))
    )
    respx.get(url__regex=r"https://api.github.com/repos/o/r/issues/\d+/timeline").mock(
        return_value=httpx.Response(200, json=[])
    )
    body = _client(database_url).get("/admin/ideas/2/children", headers=HEADERS).json()
    assert body["epic"] == 2 and body["closed"] == 1 and body["total"] == 2
    assert [c["state"] for c in body["children"]] == ["closed", "open"]


@respx.mock
def test_github_errors_are_mapped_and_hide_token(
    database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    client = _client(database_url)
    route = respx.get("https://api.github.com/repos/o/r/issues")
    route.mock(
        return_value=httpx.Response(403, headers={"x-ratelimit-remaining": "0"}, text=GH_TOKEN)
    )
    with caplog.at_level(logging.DEBUG):
        limited = client.get("/admin/ideas", headers=HEADERS)
        route.mock(return_value=httpx.Response(500, text=GH_TOKEN))
        failed = client.get("/admin/ideas", headers=HEADERS)
    assert limited.status_code == 429
    assert failed.status_code == 502
    for response in (limited, failed):
        assert GH_TOKEN not in response.text
        assert GUARD not in response.text
    assert GH_TOKEN not in caplog.text
    assert GUARD not in caplog.text


@respx.mock
def test_origin_papercut_is_listed_and_filterable(database_url: str) -> None:
    respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(
            200,
            json=[
                _issue(1, ["idea", "agent-generated"]),
                _issue(2, ["idea", "agent-generated", "papercut"]),
                _issue(3, ["idea"]),
            ],
        )
    )
    client = _client(database_url)
    ideas = client.get("/admin/ideas", headers=HEADERS).json()["ideas"]
    assert {i["number"]: i["origin"] for i in ideas} == {1: "agent", 2: "papercut", 3: "owner"}
    only = client.get("/admin/ideas?origin=papercut", headers=HEADERS)
    assert [i["number"] for i in only.json()["ideas"]] == [2]
    assert [
        i["number"]
        for i in client.get("/admin/ideas?origin=agent", headers=HEADERS).json()["ideas"]
    ] == [1]
