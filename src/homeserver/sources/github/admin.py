"""GitHub client for the Admin page: ideas, flags, epic children and the write actions.

The token stays server-side. Errors never include the token or response bodies.
The only destructive write is closing an issue; nothing is ever deleted.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Any, Literal

import httpx

from homeserver.backlog import BacklogIssue
from homeserver.ship_clock import ClosedIssue, CreatedIssue, MergedPr, ShipFacts
from homeserver.taste import TasteIssue, tag_themes, trim_quote
from homeserver.unblock import OpenIssue

API_URL = "https://api.github.com"
TIMEOUT_SECONDS = 15.0
MAX_PAGES = 5
ALL_ISSUES_MAX_PAGES = 50
_CLOSES_RE = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+#(\d+)", re.IGNORECASE)
_BRANCH_RE = re.compile(r"issue-(\d+)")
_TASK_RE = re.compile(r"^\s*[-*]\s+\[[ xX]\]\s+#(\d+)\b", re.MULTILINE)

BOARD_PROJECT_NUMBER = 7
BOARD_PROJECT_ID = "PVT_kwHOAINLJc4Bsw_b"
BOARD_STATUS_FIELD_ID = "PVTSSF_lAHOAINLJc4Bsw_bzhq9i_k"
BOARD_STATUS_OPTIONS = {"todo": "f75ad846", "in_progress": "47fc9ee4", "done": "98236657"}
BoardStatus = Literal["todo", "in_progress", "done"]

DESK_DONE_COMMENT = "Done by owner via the Unblock desk"

Origin = Literal["agent", "owner", "papercut"]
IdeaStatus = Literal["inbox", "breakdown", "parked", "ready"]
TaskStatus = Literal["queued", "working", "in_review"]


class GithubAdminError(Exception):
    """GitHub could not be reached or answered unusably (message never includes the token)."""


class GithubNotFound(GithubAdminError):
    """GitHub answered 404 (no such issue)."""


class GithubRateLimited(GithubAdminError):
    """GitHub rate limit hit."""


@dataclass(frozen=True)
class AdminIdea:
    number: int
    title: str
    url: str
    labels: list[str]
    origin: Origin
    epic: bool
    needs_human: bool
    status: IdeaStatus
    created_at: datetime | None = None
    excerpt: str = ""
    theme: str | None = None
    papercut: bool = False


@dataclass(frozen=True)
class AdminTask:
    number: int
    title: str
    url: str
    labels: list[str]
    needs_human: bool
    status: TaskStatus
    pr_url: str | None


@dataclass(frozen=True)
class AdminChild:
    number: int
    title: str
    url: str
    state: str
    pr_url: str | None


@dataclass(frozen=True)
class IssueState:
    number: int
    title: str
    url: str
    state: str
    labels: list[str]


def _to_state(raw: Any) -> IssueState:
    if not isinstance(raw, dict) or "number" not in raw:
        raise GithubAdminError("github returned an unexpected response")
    return IssueState(
        number=int(raw["number"]),
        title=str(raw.get("title", "")),
        url=str(raw.get("html_url", "")),
        state=str(raw.get("state", "open")),
        labels=[str(label["name"]) for label in raw.get("labels", []) if "name" in label],
    )


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_children(body: str | None) -> list[int]:
    """Issue numbers from the task list (`- [ ] #123`) of an epic body."""
    return [int(n) for n in _TASK_RE.findall(body or "")]


def _status(labels: set[str]) -> IdeaStatus:
    if "agent-generated" in labels:
        return "inbox"
    if "parked" in labels:
        return "parked"
    if "auto-breakdown" in labels:
        return "breakdown"
    return "ready"


EXCERPT_LIMIT = 200
_PAPERCUT_MARKER = re.compile(r"<!-- papercut-id: (\d+) -->")
_HEADING = re.compile(r"^\s*#{1,6}\s")  # a markdown heading, not "#123 is related"


def _excerpt(body: str | None) -> str:
    """The first 200 characters of the issue body without markdown heading lines."""
    lines = [ln for ln in (body or "").splitlines() if not _HEADING.match(ln)]
    text = " ".join(" ".join(lines).split())
    return text if len(text) <= EXCERPT_LIMIT else text[: EXCERPT_LIMIT - 1].rstrip() + "…"


def _created_at(raw: dict[str, Any]) -> datetime | None:
    value = raw.get("created_at")
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None


def _theme(title: str, body: str | None) -> str | None:
    first = tag_themes(title, body or "")[0]
    return None if first == "other" else first


def _origin(names: set[str]) -> Origin:
    """A papercut is the owner's own note filed by the hub: neither "agent" nor plain "owner"."""
    if "papercut" in names:
        return "papercut"
    return "agent" if "agent-generated" in names else "owner"


def _to_idea(raw: dict[str, Any]) -> AdminIdea:
    labels = [str(label["name"]) for label in raw.get("labels", []) if "name" in label]
    names = set(labels)
    return AdminIdea(
        number=int(raw["number"]),
        title=str(raw.get("title", "")),
        url=str(raw.get("html_url", "")),
        labels=labels,
        origin=_origin(names),
        epic="epic" in names,
        needs_human="needs-human" in names,
        status=_status(names),
        created_at=_created_at(raw),
        excerpt=_excerpt(raw.get("body")),
        theme=_theme(str(raw.get("title", "")), None if "papercut" in names else raw.get("body")),
        papercut="papercut" in names,
    )


def _to_open_issue(r: dict[str, Any]) -> OpenIssue:
    return OpenIssue(
        number=int(r["number"]),
        title=str(r.get("title", "")),
        body=str(r.get("body") or ""),
        labels=tuple(str(x["name"]) for x in r.get("labels", []) if "name" in x),
        created_at=_created_at(r),
    )


class GithubAdminClient:
    def __init__(self, token: str, repo: str) -> None:
        self._repo = repo
        self._client = httpx.AsyncClient(
            base_url=API_URL,
            timeout=TIMEOUT_SECONDS,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "homeserver-admin",
            },
        )

    async def __aenter__(self) -> "GithubAdminClient":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
    ) -> Any:
        try:
            response = await self._client.request(method, path, params=params, json=json)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            resp = exc.response
            if resp.status_code == 429 or (
                resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0"
            ):
                raise GithubRateLimited("github rate limit reached") from None
            if resp.status_code == 404:
                raise GithubNotFound("github request failed: HTTP 404") from None
            raise GithubAdminError(f"github request failed: HTTP {resp.status_code}") from None
        except httpx.HTTPError as exc:
            raise GithubAdminError(f"github request failed: {type(exc).__name__}") from None
        except ValueError:
            raise GithubAdminError("github returned a non-JSON body") from None

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return await self._request("GET", path, params=params)

    async def _issue_pages(
        self, path: str, params: dict[str, Any], max_pages: int = MAX_PAGES
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            data = await self._get(path, {**params, "per_page": 100, "page": page})
            if not isinstance(data, list):
                raise GithubAdminError("github returned an unexpected response")
            out.extend(d for d in data if isinstance(d, dict))
            if len(data) < 100:
                break
        return out

    async def list_ideas(self) -> list[AdminIdea]:
        raw = await self._issue_pages(
            f"/repos/{self._repo}/issues", {"labels": "idea", "state": "open"}
        )
        return [_to_idea(r) for r in raw if "pull_request" not in r]

    async def list_open_issues(self) -> list[OpenIssue]:
        """Every open non-PR issue (bodies kept in memory only, for the Unblock desk)."""
        raw = await self._issue_pages(f"/repos/{self._repo}/issues", {"state": "open"})
        return [_to_open_issue(r) for r in raw if "pull_request" not in r]

    async def list_all_issues(self, since: datetime | None = None) -> list[BacklogIssue]:
        """Open and closed non-PR issues (changed after `since` when given), for the backlog map."""
        params: dict[str, Any] = {"state": "all", "sort": "updated", "direction": "asc"}
        if since is not None:
            params["since"] = since.isoformat()
        raw = await self._issue_pages(
            f"/repos/{self._repo}/issues", params, max_pages=ALL_ISSUES_MAX_PAGES
        )
        return [
            BacklogIssue(
                number=int(r["number"]),
                title=str(r.get("title", "")),
                body=str(r.get("body") or ""),
                labels=tuple(str(x["name"]) for x in r.get("labels", []) if "name" in x),
                state=str(r.get("state", "open")),
                state_reason=r.get("state_reason"),
                closed_at=_ts(r["closed_at"]) if r.get("closed_at") else None,
                updated_at=_ts(r["updated_at"]),
            )
            for r in raw
            if "pull_request" not in r
        ]

    async def list_needs_human(self) -> list[OpenIssue]:
        """Open issues labelled `needs-human` with their bodies."""
        raw = await self._issue_pages(
            f"/repos/{self._repo}/issues", {"labels": "needs-human", "state": "open"}
        )
        return [_to_open_issue(r) for r in raw if "pull_request" not in r]

    async def list_taste_issues(self, owner: str) -> list[TasteIssue]:
        """Every `idea` issue (open and closed) with the owner's last comment as the quote."""
        raw = await self._issue_pages(
            f"/repos/{self._repo}/issues", {"labels": "idea", "state": "all"}
        )
        out: list[TasteIssue] = []
        for r in raw:
            if "pull_request" in r or any(
                lb.get("name") == "papercut" for lb in r.get("labels", [])
            ):
                continue  # papercuts are the owner's own notes, not ideas to learn taste from
            number = int(r["number"])
            comments = (
                await self._issue_pages(f"/repos/{self._repo}/issues/{number}/comments", {})
                if int(r.get("comments") or 0)
                else []
            )
            mine = [
                str(c.get("body") or "")
                for c in comments
                if str((c.get("user") or {}).get("login", "")).lower() == owner.lower()
                and str(c.get("body") or "").strip()
            ]
            out.append(
                TasteIssue(
                    number=number,
                    title=str(r.get("title", "")),
                    body=str(r.get("body") or ""),
                    state=str(r.get("state", "open")),
                    state_reason=r.get("state_reason"),
                    labels=[str(x["name"]) for x in r.get("labels", []) if "name" in x],
                    created_at=_ts(r["created_at"]),
                    closed_at=_ts(r["closed_at"]) if r.get("closed_at") else None,
                    owner_quote=trim_quote(mine[-1]) if mine else None,
                )
            )
        return out

    async def _board_in_progress(self) -> set[int]:
        """Numbers of issues whose board Status is In Progress."""
        out: set[int] = set()
        cursor: str | None = None
        for _ in range(MAX_PAGES):
            data = await self._graphql(
                "query($p:ID!,$c:String){node(id:$p){... on ProjectV2{items(first:100,after:$c)"
                "{pageInfo{hasNextPage endCursor} nodes{content{... on Issue{number}} "
                'fieldValueByName(name:"Status"){... on ProjectV2ItemFieldSingleSelectValue'
                "{optionId}}}}}}}",
                {"p": BOARD_PROJECT_ID, "c": cursor},
            )
            items = (data.get("node") or {}).get("items") or {}
            for node in items.get("nodes") or []:
                number = (node.get("content") or {}).get("number")
                option = (node.get("fieldValueByName") or {}).get("optionId")
                if number is not None and option == BOARD_STATUS_OPTIONS["in_progress"]:
                    out.add(int(number))
            page = items.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            cursor = page.get("endCursor")
        return out

    async def list_tasks(self) -> list[AdminTask]:
        """Open issues that are neither ideas nor epics, newest first, with a derived status."""
        issues = await self._issue_pages(f"/repos/{self._repo}/issues", {"state": "open"})
        pulls = await self._issue_pages(f"/repos/{self._repo}/pulls", {"state": "open"})
        pr_for: dict[int, str] = {}
        for pr in pulls:
            text = f"{pr.get('body') or ''} {pr.get('title') or ''}"
            numbers = {int(n) for n in _CLOSES_RE.findall(text)}
            numbers |= {int(n) for n in _BRANCH_RE.findall(str((pr.get("head") or {}).get("ref")))}
            for n in numbers:
                pr_for.setdefault(n, str(pr.get("html_url", "")))
        try:
            working = await self._board_in_progress()
        except GithubAdminError:
            working = set()  # board is best effort: fall back to PR-based status only
        out: list[AdminTask] = []
        for raw in issues:
            if "pull_request" in raw:
                continue
            labels = [str(x["name"]) for x in raw.get("labels", []) if "name" in x]
            if "idea" in labels or "epic" in labels:
                continue
            number = int(raw["number"])
            pr_url = pr_for.get(number)
            status: TaskStatus = (
                "in_review" if pr_url else "working" if number in working else "queued"
            )
            out.append(
                AdminTask(
                    number=number,
                    title=str(raw.get("title", "")),
                    url=str(raw.get("html_url", "")),
                    labels=labels,
                    needs_human="needs-human" in labels,
                    status=status,
                    pr_url=pr_url,
                )
            )
        return sorted(out, key=lambda t: t.number, reverse=True)

    async def _linked_pr(self, number: int) -> str | None:
        events = await self._get(f"/repos/{self._repo}/issues/{number}/timeline", {"per_page": 100})
        if not isinstance(events, list):
            return None
        for event in events:
            if not isinstance(event, dict) or event.get("event") != "cross-referenced":
                continue
            issue = (event.get("source") or {}).get("issue") or {}
            if "pull_request" in issue and issue.get("html_url"):
                return str(issue["html_url"])
        return None

    async def children(self, epic: int) -> list[AdminChild]:
        parent = await self._get(f"/repos/{self._repo}/issues/{epic}")
        if not isinstance(parent, dict):
            raise GithubAdminError("github returned an unexpected response")
        out: list[AdminChild] = []
        for number in parse_children(parent.get("body")):
            raw = await self._get(f"/repos/{self._repo}/issues/{number}")
            if not isinstance(raw, dict):
                raise GithubAdminError("github returned an unexpected response")
            out.append(
                AdminChild(
                    number=number,
                    title=str(raw.get("title", "")),
                    url=str(raw.get("html_url", "")),
                    state=str(raw.get("state", "open")),
                    pr_url=await self._linked_pr(number),
                )
            )
        return out

    # ---- write actions -------------------------------------------------

    async def get_issue(self, number: int) -> IssueState:
        return _to_state(await self._get(f"/repos/{self._repo}/issues/{number}"))

    async def set_labels(self, number: int, labels: list[str]) -> list[str]:
        """Replace the full label set of an issue."""
        data = await self._request(
            "PUT", f"/repos/{self._repo}/issues/{number}/labels", json={"labels": labels}
        )
        if not isinstance(data, list):
            raise GithubAdminError("github returned an unexpected response")
        return [str(d["name"]) for d in data if isinstance(d, dict) and "name" in d]

    async def update_issue(self, number: int, fields: dict[str, Any]) -> IssueState:
        return _to_state(
            await self._request("PATCH", f"/repos/{self._repo}/issues/{number}", json=fields)
        )

    async def comment(self, number: int, body: str) -> None:
        await self._request(
            "POST", f"/repos/{self._repo}/issues/{number}/comments", json={"body": body}
        )

    async def close_issue(self, number: int) -> bool:
        """Close an issue as completed with a note, then set its board item to Done.

        Returns whether the board was updated (best effort: the close itself already happened).
        """
        await self.comment(number, DESK_DONE_COMMENT)
        await self.update_issue(number, {"state": "closed", "state_reason": "completed"})
        try:
            await self.set_board_status(number, "done")
        except GithubAdminError:
            return False
        return True

    async def papercut_issue_numbers(self) -> dict[int, int]:
        """Papercut id to issue number, read from the `papercut-id` marker in each issue."""
        raw = await self._issue_pages(
            f"/repos/{self._repo}/issues", {"labels": "papercut", "state": "all"}
        )
        found: dict[int, int] = {}
        for r in raw:
            m = _PAPERCUT_MARKER.search(str(r.get("body") or ""))
            if m and "pull_request" not in r:
                found.setdefault(int(m.group(1)), int(r["number"]))
        return found

    async def create_issue(self, title: str, body: str, labels: list[str]) -> IssueState:
        return _to_state(
            await self._request(
                "POST",
                f"/repos/{self._repo}/issues",
                json={"title": title, "body": body, "labels": labels},
            )
        )

    async def _graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        data = await self._request(
            "POST", "/graphql", json={"query": query, "variables": variables}
        )
        if (
            not isinstance(data, dict)
            or data.get("errors")
            or not isinstance(data.get("data"), dict)
        ):
            raise GithubAdminError("github graphql request failed")
        return dict(data["data"])

    async def board_item(self, number: int) -> str:
        """Id of the issue's item on Project #7, adding the item if it is missing."""
        owner, _, name = self._repo.partition("/")
        found = await self._graphql(
            "query($o:String!,$n:String!,$i:Int!){repository(owner:$o,name:$n){issue(number:$i)"
            "{id projectItems(first:20){nodes{id project{number}}}}}}",
            {"o": owner, "n": name, "i": number},
        )
        issue = (found.get("repository") or {}).get("issue") or {}
        if "id" not in issue:
            raise GithubAdminError("github graphql request failed")
        item_id: str | None = None
        for node in (issue.get("projectItems") or {}).get("nodes") or []:
            if (node.get("project") or {}).get("number") == BOARD_PROJECT_NUMBER:
                item_id = str(node["id"])
                break
        if item_id is None:
            added = await self._graphql(
                "mutation($p:ID!,$c:ID!){addProjectV2ItemById(input:{projectId:$p,contentId:$c})"
                "{item{id}}}",
                {"p": BOARD_PROJECT_ID, "c": issue["id"]},
            )
            item_id = str(((added.get("addProjectV2ItemById") or {}).get("item") or {}).get("id"))
        return item_id

    async def set_board_status(
        self, number: int, status: BoardStatus, item_id: str | None = None
    ) -> None:
        """Set the Status of the issue's item on Project #7 (look the item up unless given)."""
        if item_id is None:
            item_id = await self.board_item(number)
        await self._graphql(
            "mutation($p:ID!,$i:ID!,$f:ID!,$o:String!){updateProjectV2ItemFieldValue(input:"
            "{projectId:$p,itemId:$i,fieldId:$f,value:{singleSelectOptionId:$o}})"
            "{projectV2Item{id}}}",
            {
                "p": BOARD_PROJECT_ID,
                "i": item_id,
                "f": BOARD_STATUS_FIELD_ID,
                "o": BOARD_STATUS_OPTIONS[status],
            },
        )

    # ---- ship clock ----------------------------------------------------

    async def _merged_prs(self, since: datetime) -> list[MergedPr]:
        out: list[MergedPr] = []
        for page in range(1, MAX_PAGES + 1):
            data = await self._get(
                f"/repos/{self._repo}/pulls",
                {
                    "state": "closed",
                    "sort": "updated",
                    "direction": "desc",
                    "per_page": 100,
                    "page": page,
                },
            )
            if not isinstance(data, list):
                raise GithubAdminError("github returned an unexpected response")
            for pr in data:
                if not isinstance(pr, dict):
                    continue
                if pr.get("merged_at") and _ts(pr["merged_at"]) >= since:
                    text = f"{pr.get('body') or ''} {pr.get('title') or ''}"
                    numbers = {int(n) for n in _CLOSES_RE.findall(text)}
                    numbers |= {
                        int(n) for n in _BRANCH_RE.findall(str((pr.get("head") or {}).get("ref")))
                    }
                    out.append(
                        MergedPr(
                            closes=frozenset(numbers),
                            created_at=_ts(pr["created_at"]),
                            merged_at=_ts(pr["merged_at"]),
                            number=int(pr.get("number") or 0),
                        )
                    )
            oldest = data[-1].get("updated_at") if data and isinstance(data[-1], dict) else None
            if len(data) < 100 or (oldest and _ts(oldest) < since):
                break
        return out

    async def ship_facts(self, since: datetime) -> ShipFacts:
        """Counts and timestamps for the ship clock; nothing textual is kept."""
        closed_raw = await self._issue_pages(
            f"/repos/{self._repo}/issues", {"state": "closed", "since": since.isoformat()}
        )
        closed: list[ClosedIssue] = []
        created: list[CreatedIssue] = []
        for r in closed_raw:
            labels = {str(x["name"]) for x in r.get("labels", []) if "name" in x}
            if "pull_request" not in r and r.get("created_at") and _ts(r["created_at"]) >= since:
                created.append(
                    CreatedIssue(int(r["number"]), _ts(r["created_at"]), "needs-human" in labels)
                )
            if (
                "pull_request" in r
                or labels & {"idea", "epic"}
                or r.get("state_reason") == "not_planned"
                or not r.get("closed_at")
                or _ts(r["closed_at"]) < since
            ):
                continue
            closed.append(
                ClosedIssue(
                    number=int(r["number"]),
                    created_at=_ts(r["created_at"]),
                    closed_at=_ts(r["closed_at"]),
                    needs_human="needs-human" in labels,
                )
            )
        merged = await self._merged_prs(since)
        queue = stalled = 0
        for r in await self._issue_pages(f"/repos/{self._repo}/issues", {"state": "open"}):
            labels = {str(x["name"]) for x in r.get("labels", []) if "name" in x}
            if "pull_request" not in r and r.get("created_at") and _ts(r["created_at"]) >= since:
                created.append(
                    CreatedIssue(int(r["number"]), _ts(r["created_at"]), "needs-human" in labels)
                )
            if "pull_request" in r or labels & {"idea", "epic"}:
                continue
            if "needs-human" in labels:
                stalled += 1
            else:
                queue += 1
        ideas = await self._issue_pages(
            f"/repos/{self._repo}/issues", {"labels": "auto-breakdown", "state": "all"}
        )
        counts = [n for n in (len(parse_children(str(r.get("body") or ""))) for r in ideas) if n]
        return ShipFacts(
            closed=closed,
            merged=merged,
            queue_length=queue,
            stalled_human=stalled,
            idea_children=counts,
            created=created,
        )
