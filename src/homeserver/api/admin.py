import hmac
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from homeserver.sources.github.admin import (
    AdminChild,
    AdminIdea,
    GithubAdminClient,
    GithubAdminError,
    GithubRateLimited,
)

router = APIRouter(prefix="/admin")


class IdeaOut(BaseModel):
    number: int
    title: str
    url: str
    labels: list[str]
    origin: Literal["agent", "owner"]
    epic: bool
    needs_human: bool
    status: Literal["inbox", "breakdown", "parked", "ready"]


class IdeasOut(BaseModel):
    ideas: list[IdeaOut]


class ChildOut(BaseModel):
    number: int
    title: str
    url: str
    state: str
    pr_url: str | None


class ChildrenOut(BaseModel):
    epic: int
    children: list[ChildOut]
    closed: int
    total: int


class InboxCount(BaseModel):
    count: int


async def admin_client(
    request: Request,
    x_admin_token: Annotated[str | None, Header()] = None,
) -> AsyncIterator[GithubAdminClient]:
    """Guard (fails closed) plus a GitHub client that lives for one request."""
    settings = request.app.state.settings
    if settings.admin_token is None or settings.github_admin_token is None:
        raise HTTPException(status_code=404, detail="Not Found")
    expected = settings.admin_token.get_secret_value().encode()
    given = (x_admin_token or "").encode()
    if not hmac.compare_digest(given, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing admin token")
    async with GithubAdminClient(
        settings.github_admin_token.get_secret_value(), settings.github_repo
    ) as client:
        yield client


Client = Annotated[GithubAdminClient, Depends(admin_client)]


def _http_error(exc: GithubAdminError) -> HTTPException:
    if isinstance(exc, GithubRateLimited):
        return HTTPException(status_code=429, detail="GitHub rate limit reached")
    return HTTPException(status_code=502, detail="GitHub request failed")


def _idea_out(i: AdminIdea) -> IdeaOut:
    return IdeaOut(**vars(i))


def _child_out(c: AdminChild) -> ChildOut:
    return ChildOut(**vars(c))


@router.get("/ideas", response_model=IdeasOut)
async def list_ideas(
    client: Client,
    origin: Literal["agent", "owner"] | None = None,
    epic: bool | None = None,
    needs_human: bool | None = None,
    status: Literal["inbox", "breakdown", "parked", "ready"] | None = None,
) -> IdeasOut:
    try:
        ideas = await client.list_ideas()
    except GithubAdminError as exc:
        raise _http_error(exc) from None
    keep = [
        i
        for i in ideas
        if (origin is None or i.origin == origin)
        and (epic is None or i.epic == epic)
        and (needs_human is None or i.needs_human == needs_human)
        and (status is None or i.status == status)
    ]
    return IdeasOut(ideas=[_idea_out(i) for i in keep])


@router.get("/ideas/{number}/children", response_model=ChildrenOut)
async def idea_children(number: int, client: Client) -> ChildrenOut:
    try:
        children = await client.children(number)
    except GithubAdminError as exc:
        raise _http_error(exc) from None
    return ChildrenOut(
        epic=number,
        children=[_child_out(c) for c in children],
        closed=sum(1 for c in children if c.state == "closed"),
        total=len(children),
    )


@router.get("/inbox/count", response_model=InboxCount)
async def inbox_count(client: Client) -> InboxCount:
    try:
        ideas = await client.list_ideas()
    except GithubAdminError as exc:
        raise _http_error(exc) from None
    return InboxCount(count=sum(1 for i in ideas if i.status == "inbox"))
