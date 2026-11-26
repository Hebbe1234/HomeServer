import httpx
import pytest
import respx

from homeserver.sources.github.admin import (
    AdminIdea,
    GithubAdminClient,
    GithubAdminError,
    GithubRateLimited,
    parse_children,
)

REPO = "o/r"
TOKEN = "ghp_secret_value"  # noqa: S105 - synthetic


def _issue(n: int, labels: list[str], title: str = "t", body: str = "") -> dict[str, object]:
    return {
        "number": n,
        "title": title,
        "body": body,
        "state": "open",
        "html_url": f"https://github.com/o/r/issues/{n}",
        "labels": [{"name": name} for name in labels],
    }


def test_parse_children_reads_task_list() -> None:
    body = "x\n## Children\n- [ ] #563\n- [x] #564 done\n* [ ] #10\nnot a task #99\n"
    assert parse_children(body) == [563, 564, 10]


def test_parse_children_empty() -> None:
    assert parse_children(None) == []
    assert parse_children("nothing") == []


@respx.mock
async def test_list_ideas_maps_flags_and_skips_prs() -> None:
    route = respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(
            200,
            json=[
                _issue(1, ["idea", "agent-generated"]),
                _issue(2, ["idea", "epic", "needs-human", "auto-breakdown"], body="- [ ] #3"),
                {**_issue(3, ["idea"]), "pull_request": {}},
                _issue(4, ["idea", "parked"]),
                _issue(5, ["idea"]),
            ],
        )
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        ideas = await client.list_ideas()
    assert route.calls.last.request.headers["authorization"] == f"Bearer {TOKEN}"
    assert [i.number for i in ideas] == [1, 2, 4, 5]
    by = {i.number: i for i in ideas}
    assert by[1] == AdminIdea(
        number=1,
        title="t",
        url="https://github.com/o/r/issues/1",
        labels=["idea", "agent-generated"],
        origin="agent",
        epic=False,
        needs_human=False,
        status="inbox",
    )
    assert by[2].epic and by[2].needs_human and by[2].origin == "owner"
    assert by[2].status == "breakdown"
    assert by[4].status == "parked"
    assert by[5].status == "ready"


@respx.mock
async def test_children_with_state_and_linked_pr() -> None:
    respx.get("https://api.github.com/repos/o/r/issues/10").mock(
        return_value=httpx.Response(200, json=_issue(10, ["idea"], body="- [ ] #11\n- [ ] #12"))
    )
    respx.get("https://api.github.com/repos/o/r/issues/11").mock(
        return_value=httpx.Response(200, json={**_issue(11, []), "state": "closed"})
    )
    respx.get("https://api.github.com/repos/o/r/issues/12").mock(
        return_value=httpx.Response(200, json=_issue(12, []))
    )
    respx.get("https://api.github.com/repos/o/r/issues/11/timeline").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"event": "labeled"},
                {
                    "event": "cross-referenced",
                    "source": {
                        "issue": {
                            "number": 40,
                            "html_url": "https://github.com/o/r/pull/40",
                            "pull_request": {},
                        }
                    },
                },
            ],
        )
    )
    respx.get("https://api.github.com/repos/o/r/issues/12/timeline").mock(
        return_value=httpx.Response(200, json=[])
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        children = await client.children(10)
    assert [(c.number, c.state, c.pr_url) for c in children] == [
        (11, "closed", "https://github.com/o/r/pull/40"),
        (12, "open", None),
    ]


@respx.mock
async def test_rate_limit_and_http_errors_never_leak_token() -> None:
    respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(403, headers={"x-ratelimit-remaining": "0"}, text=TOKEN)
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        with pytest.raises(GithubRateLimited) as info:
            await client.list_ideas()
    assert TOKEN not in str(info.value)

    respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(500, text=TOKEN)
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        with pytest.raises(GithubAdminError) as info2:
            await client.list_ideas()
    assert TOKEN not in str(info2.value)
    assert not isinstance(info2.value, GithubRateLimited)


@respx.mock
async def test_network_error_is_wrapped() -> None:
    respx.get("https://api.github.com/repos/o/r/issues").mock(side_effect=httpx.ConnectError("x"))
    async with GithubAdminClient(TOKEN, REPO) as client:
        with pytest.raises(GithubAdminError):
            await client.list_ideas()
