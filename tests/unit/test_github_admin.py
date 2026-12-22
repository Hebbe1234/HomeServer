import httpx
import pytest
import respx

from homeserver.sources.github.admin import (
    AdminIdea,
    GithubAdminClient,
    GithubAdminError,
    GithubRateLimited,
    _excerpt,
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
        created_at=None,
        excerpt="",
        theme=None,
    )
    assert by[2].epic and by[2].needs_human and by[2].origin == "owner"
    assert by[2].status == "breakdown"
    assert by[4].status == "parked"
    assert by[5].status == "ready"


@respx.mock
async def test_list_ideas_carries_age_excerpt_and_theme() -> None:
    long_body = "## What\n" + "word " * 100
    respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    **_issue(1, ["idea"], title="Rain forecast tile", body=long_body),
                    "created_at": "2026-12-01T10:00:00Z",
                },
                _issue(2, ["idea"], title="Zzz", body=""),
            ],
        )
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        by = {i.number: i for i in await client.list_ideas()}
    assert by[1].created_at is not None and by[1].created_at.isoformat().startswith(
        "2026-12-01T10:00:00"
    )
    assert not by[1].excerpt.startswith("#")
    assert 0 < len(by[1].excerpt) <= 200
    assert by[1].theme == "weather"
    assert by[2].created_at is None and by[2].excerpt == "" and by[2].theme is None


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


def _idea(n: int, comments: int, state: str = "open", **extra: object) -> dict[str, object]:
    return {
        **_issue(n, ["idea", "agent-generated"], title=f"Idea {n}", body="b"),
        "state": state,
        "state_reason": "not_planned" if state == "closed" else None,
        "comments": comments,
        "created_at": "2026-11-01T08:00:00Z",
        "closed_at": "2026-11-05T08:00:00Z" if state == "closed" else None,
        **extra,
    }


@respx.mock
async def test_list_taste_issues_paginates_and_keeps_owner_quotes_only() -> None:
    page1 = [_idea(i, 0) for i in range(1, 101)]
    page1[0] = _idea(1, 3, state="closed")
    page2 = [_idea(101, 0), {**_idea(102, 0), "pull_request": {}}]
    issues = respx.get("https://api.github.com/repos/o/r/issues").mock(
        side_effect=[
            httpx.Response(200, json=page1),
            httpx.Response(200, json=page2),
        ]
    )
    long = "x" * 300
    respx.get("https://api.github.com/repos/o/r/issues/1/comments").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"user": {"login": "Owner"}, "body": "first"},
                {"user": {"login": "some-bot"}, "body": "bot noise"},
                {"user": {"login": "owner"}, "body": long},
            ],
        )
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        result = await client.list_taste_issues("owner")
    assert len(result) == 101  # the pull request is skipped
    assert issues.calls[0].request.url.params["state"] == "all"
    first = result[0]
    assert first.state == "closed" and first.state_reason == "not_planned"
    assert first.closed_at is not None and first.labels == ["idea", "agent-generated"]
    assert first.owner_quote is not None and len(first.owner_quote) == 200
    assert result[1].owner_quote is None


@respx.mock
async def test_list_taste_issues_error_hides_token() -> None:
    respx.get("https://api.github.com/repos/o/r/issues").mock(return_value=httpx.Response(500))
    async with GithubAdminClient(TOKEN, REPO) as client:
        with pytest.raises(GithubAdminError) as err:
            await client.list_taste_issues("owner")
    assert TOKEN not in str(err.value)


def test_excerpt_keeps_lines_starting_with_an_issue_number() -> None:
    assert _excerpt("#123 is related\n## Heading\ntext") == "#123 is related text"


def test_papercut_label_sets_the_papercut_flag() -> None:
    from homeserver.sources.github.admin import _to_idea

    plain = _to_idea(_issue(1, ["idea", "agent-generated"]))
    cut = _to_idea(_issue(2, ["idea", "agent-generated", "papercut"]))
    assert plain.papercut is False and cut.papercut is True
    # A papercut is the owner's own note filed by the hub: it is neither "agent" nor plain "owner".
    assert plain.origin == "agent" and cut.origin == "papercut"
    assert _to_idea(_issue(3, ["idea", "papercut"])).origin == "papercut"


def test_a_papercut_theme_comes_from_its_title_not_the_boilerplate() -> None:
    from homeserver.sources.github.admin import _to_idea

    raw = _issue(
        3,
        ["idea", "agent-generated", "papercut"],
        title="Idea: Papercut - rain tile too small",
        body="> rain tile too small\n\nNothing acts on this until the owner approves it on Admin.",
    )
    assert _to_idea(raw).theme == "weather"
    boiler = _issue(
        4, ["idea", "papercut"], title="Idea: Papercut - zzz", body="approves on the Admin page"
    )
    assert _to_idea(boiler).theme is None


@respx.mock
async def test_the_taste_ledger_skips_papercut_issues() -> None:
    respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(
            200,
            json=[
                {**_issue(1, ["idea"]), "created_at": "2026-12-01T10:00:00Z", "state": "closed"},
                {
                    **_issue(2, ["idea", "papercut"]),
                    "created_at": "2026-12-01T10:00:00Z",
                    "state": "closed",
                },
            ],
        )
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        issues = await client.list_taste_issues("owner")
    assert [i.number for i in issues] == [1]


@respx.mock
async def test_list_needs_human_keeps_bodies_and_skips_prs() -> None:
    route = respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    **_issue(1, ["needs-human"], "Human: x", "- [ ] a"),
                    "created_at": "2026-12-01T10:00:00Z",
                },
                {**_issue(2, ["needs-human"]), "pull_request": {}},
            ],
        )
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        found = await client.list_needs_human()
    assert route.calls.last.request.url.params["labels"] == "needs-human"
    assert [i.number for i in found] == [1]
    assert found[0].body == "- [ ] a" and found[0].labels == ("needs-human",)
    assert found[0].created_at is not None and found[0].created_at.day == 1


@respx.mock
async def test_list_open_issues_skips_prs() -> None:
    respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(
            200, json=[_issue(1, []), {**_issue(2, []), "pull_request": {}}, _issue(3, ["x"])]
        )
    )
    async with GithubAdminClient(TOKEN, REPO) as client:
        found = await client.list_open_issues()
    assert [i.number for i in found] == [1, 3]


@respx.mock
async def test_list_all_issues_maps_fields_skips_prs_and_sends_since() -> None:
    from datetime import UTC, datetime

    rows = [
        {
            **_issue(1, ["idea"], body="hello"),
            "state": "closed",
            "state_reason": "not_planned",
            "closed_at": "2026-12-02T10:00:00Z",
            "updated_at": "2026-12-02T10:00:01Z",
        },
        {**_issue(2, []), "updated_at": "2026-12-03T10:00:00Z", "pull_request": {}},
        {**_issue(3, ["epic"]), "updated_at": "2026-12-04T10:00:00Z"},
    ]
    route = respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(200, json=rows)
    )
    since = datetime(2026, 12, 1, tzinfo=UTC)
    async with GithubAdminClient(TOKEN, REPO) as client:
        result = await client.list_all_issues(since)
    params = route.calls[0].request.url.params
    assert params["state"] == "all" and params["since"].startswith("2026-12-01")
    assert [i.number for i in result] == [1, 3]
    first = result[0]
    assert first.state == "closed" and first.state_reason == "not_planned"
    assert first.closed_at is not None and first.labels == ("idea",) and first.body == "hello"
    assert first.updated_at == datetime(2026, 12, 2, 10, 0, 1, tzinfo=UTC)
    assert result[1].closed_at is None


@respx.mock
async def test_list_all_issues_error_hides_token() -> None:
    respx.get("https://api.github.com/repos/o/r/issues").mock(return_value=httpx.Response(500))
    async with GithubAdminClient(TOKEN, REPO) as client:
        with pytest.raises(GithubAdminError) as err:
            await client.list_all_issues()
    assert TOKEN not in str(err.value)
