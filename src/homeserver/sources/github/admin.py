"""Read-only GitHub client for the Admin page: ideas, flags and epic children.

The token stays server-side. Errors never include the token or response bodies.
"""

import re
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Literal

import httpx

API_URL = "https://api.github.com"
TIMEOUT_SECONDS = 15.0
MAX_PAGES = 5
_TASK_RE = re.compile(r"^\s*[-*]\s+\[[ xX]\]\s+#(\d+)\b", re.MULTILINE)

Origin = Literal["agent", "owner"]
IdeaStatus = Literal["inbox", "breakdown", "parked", "ready"]


class GithubAdminError(Exception):
    """GitHub could not be reached or answered unusably (message never includes the token)."""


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


@dataclass(frozen=True)
class AdminChild:
    number: int
    title: str
    url: str
    state: str
    pr_url: str | None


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


def _to_idea(raw: dict[str, Any]) -> AdminIdea:
    labels = [str(label["name"]) for label in raw.get("labels", []) if "name" in label]
    names = set(labels)
    return AdminIdea(
        number=int(raw["number"]),
        title=str(raw.get("title", "")),
        url=str(raw.get("html_url", "")),
        labels=labels,
        origin="agent" if "agent-generated" in names else "owner",
        epic="epic" in names,
        needs_human="needs-human" in names,
        status=_status(names),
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

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = await self._client.get(path, params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            resp = exc.response
            if resp.status_code == 429 or (
                resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0"
            ):
                raise GithubRateLimited("github rate limit reached") from None
            raise GithubAdminError(f"github request failed: HTTP {resp.status_code}") from None
        except httpx.HTTPError as exc:
            raise GithubAdminError(f"github request failed: {type(exc).__name__}") from None
        except ValueError:
            raise GithubAdminError("github returned a non-JSON body") from None

    async def _issue_pages(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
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
