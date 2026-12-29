import asyncio
import hmac
import logging
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.github.admin import (
    AdminChild,
    AdminIdea,
    AdminTask,
    GithubAdminClient,
    GithubAdminError,
    GithubRateLimited,
    IssueState,
)
from homeserver.store.repo import UNDOABLE_ACTIONS, Repository

router = APIRouter(prefix="/admin")
logger = logging.getLogger(__name__)
ACTOR = "admin"


class IdeaOut(BaseModel):
    number: int
    title: str
    url: str
    labels: list[str]
    origin: Literal["agent", "owner", "papercut"]
    epic: bool
    needs_human: bool
    status: Literal["inbox", "breakdown", "parked", "ready"]
    created_at: datetime | None = None
    excerpt: str = ""
    theme: str | None = None
    papercut: bool = False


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
    origin: Literal["agent", "owner", "papercut"] | None = None,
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


# ---- write actions -------------------------------------------------------


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


Repo = Annotated[Repository, Depends(get_repo)]
Action = Literal["auto-breakdown", "approve", "reject", "park"]
_TOGGLE_LABELS = {"auto-breakdown": "auto-breakdown", "park": "parked"}


class ToggleIn(BaseModel):
    """`enabled` forces the label on/off; omitted means flip it."""

    enabled: bool | None = None


class RejectIn(BaseModel):
    comment: str | None = Field(default=None, max_length=5000)


class IdeaCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    body: str = Field(default="", max_length=60000)
    auto_breakdown: bool = False


class IdeaPatchIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=256)
    body: str | None = Field(default=None, max_length=60000)
    epic: bool | None = None
    needs_human: bool | None = None

    @model_validator(mode="after")
    def _something(self) -> "IdeaPatchIn":
        if all(v is None for v in (self.title, self.body, self.epic, self.needs_human)):
            raise ValueError("nothing to change")
        return self


class BulkIn(BaseModel):
    numbers: list[int] = Field(min_length=1, max_length=50)
    action: Action
    enabled: bool | None = None
    comment: str | None = Field(default=None, max_length=5000)


class ActionOut(BaseModel):
    number: int
    action: str
    labels: list[str]
    state: str
    board_synced: bool = True
    audit_id: int | None = None


class TaskCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    body: str = Field(default="", max_length=60000)
    needs_human: bool = False


class TaskOut(BaseModel):
    number: int
    title: str
    url: str
    labels: list[str]
    needs_human: bool
    status: Literal["queued", "working", "in_review"]
    pr_url: str | None


class TasksOut(BaseModel):
    tasks: list[TaskOut]


class CreatedOut(BaseModel):
    number: int
    url: str
    labels: list[str]
    board_synced: bool


class BulkItem(BaseModel):
    number: int
    ok: bool
    error: str | None = None
    result: ActionOut | None = None


class BulkOut(BaseModel):
    results: list[BulkItem]
    succeeded: int
    failed: int


class UndoIn(BaseModel):
    """Optional: undo exactly this audit row instead of the latest one."""

    audit_id: int | None = None


class UndoOut(BaseModel):
    undone_audit_id: int
    action: str
    number: int
    labels: list[str]
    board_synced: bool


class AuditOut(BaseModel):
    id: int
    at: str
    actor: str
    action: str
    number: int
    previous_labels: list[str]
    undone: bool


class AuditListOut(BaseModel):
    entries: list[AuditOut]


def _with_label(labels: list[str], label: str, on: bool | None) -> list[str]:
    present = label in labels
    want = (not present) if on is None else on
    if want and not present:
        return [*labels, label]
    if not want and present:
        return [x for x in labels if x != label]
    return list(labels)


async def _board(client: GithubAdminClient, number: int, status: Literal["todo", "done"]) -> bool:
    """Board sync is best effort: the issue change already happened, so only report it."""
    try:
        await client.set_board_status(number, status)
    except GithubAdminError:
        logger.warning("board status sync failed for #%s", number)
        return False
    return True


@dataclass
class _Done:
    """The GitHub side of one action; the audit row is written only after it succeeded."""

    before: IssueState
    labels: list[str]
    state: str
    board: bool


async def _apply(
    client: GithubAdminClient,
    action: Action,
    number: int,
    enabled: bool | None,
    comment: str | None,
) -> _Done:
    """Change one issue on GitHub. Safe to run for several issues at once (no database)."""
    before = await client.get_issue(number)

    async def post_comment() -> None:
        if not comment:
            return
        try:
            await client.comment(number, comment)
        except GithubAdminError:
            logger.warning("%s reason comment failed for #%s", action, number)

    if action != "reject":
        if action == "approve":
            labels = _with_label(before.labels, "agent-generated", False)
        else:
            labels = _with_label(before.labels, _TOGGLE_LABELS[action], enabled)
        if labels != before.labels:
            await client.set_labels(number, labels)
        if action == "approve":
            await post_comment()
        return _Done(before, labels, before.state, True)

    labels = _with_label(before.labels, "wontfix", True)

    # Labels, state and reason in one call; the comment goes out at the same time.
    # The board is synced after the response (see _sync_board_done).
    await asyncio.gather(
        client.update_issue(
            number, {"labels": labels, "state": "closed", "state_reason": "not_planned"}
        ),
        post_comment(),
    )
    return _Done(before, labels, "closed", True)


async def _sync_board_done(settings: Settings, number: int) -> None:
    """Best effort, after the response: a rejected idea moves to Done on the board."""
    if settings.github_admin_token is None:
        return
    try:
        async with GithubAdminClient(
            settings.github_admin_token.get_secret_value(), settings.github_repo
        ) as client:
            await client.set_board_status(number, "done")
    except GithubAdminError:
        logger.warning("board status sync failed for #%s", number)


def _record(repo: Repository, clock: Clock, action: Action, number: int, done: _Done) -> ActionOut:
    """Write the audit row; called only once GitHub accepted the change."""
    try:
        entry = repo.add_audit(
            at=clock.now(),
            actor=ACTOR,
            action=action,
            issue_number=number,
            previous_labels=done.before.labels,
            previous_state=done.before.state,
        )
        repo.session.commit()
    except BaseException:
        repo.session.rollback()
        raise
    return ActionOut(
        number=number,
        action=action,
        labels=done.labels,
        state=done.state,
        board_synced=done.board,
        audit_id=entry.id,
    )


async def _perform(
    client: GithubAdminClient,
    repo: Repository,
    clock: Clock,
    action: Action,
    number: int,
    enabled: bool | None,
    comment: str | None,
) -> ActionOut:
    return _record(
        repo, clock, action, number, await _apply(client, action, number, enabled, comment)
    )


def _clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


BULK_CONCURRENCY = 4


@router.post("/ideas/bulk", response_model=BulkOut)
async def bulk(
    body: BulkIn, request: Request, client: Client, repo: Repo, tasks: BackgroundTasks
) -> BulkOut:
    numbers = list(dict.fromkeys(body.numbers))
    gate = asyncio.Semaphore(BULK_CONCURRENCY)

    async def one(number: int) -> _Done | GithubAdminError:
        async with gate:
            try:
                return await _apply(client, body.action, number, body.enabled, body.comment)
            except GithubAdminError as exc:
                return exc

    outcomes = await asyncio.gather(*(one(n) for n in numbers))
    results: list[BulkItem] = []
    for number, outcome in zip(numbers, outcomes, strict=True):
        if isinstance(outcome, GithubAdminError):
            results.append(BulkItem(number=number, ok=False, error=_http_error(outcome).detail))
        else:
            out = _record(repo, _clock(request), body.action, number, outcome)
            if body.action == "reject":
                tasks.add_task(_sync_board_done, request.app.state.settings, number)
            results.append(BulkItem(number=number, ok=True, result=out))
    ok = sum(1 for r in results if r.ok)
    return BulkOut(results=results, succeeded=ok, failed=len(results) - ok)


async def _single(
    request: Request,
    client: GithubAdminClient,
    repo: Repository,
    tasks: BackgroundTasks,
    action: Action,
    number: int,
    enabled: bool | None = None,
    comment: str | None = None,
) -> ActionOut:
    try:
        out = await _perform(client, repo, _clock(request), action, number, enabled, comment)
    except GithubAdminError as exc:
        raise _http_error(exc) from None
    if action == "reject":
        tasks.add_task(_sync_board_done, request.app.state.settings, number)
    return out


@router.post("/ideas/{number}/auto-breakdown", response_model=ActionOut)
async def auto_breakdown(
    number: int,
    request: Request,
    client: Client,
    repo: Repo,
    tasks: BackgroundTasks,
    body: ToggleIn | None = None,
) -> ActionOut:
    enabled = body.enabled if body else None
    return await _single(request, client, repo, tasks, "auto-breakdown", number, enabled)


@router.post("/ideas/{number}/park", response_model=ActionOut)
async def park(
    number: int,
    request: Request,
    client: Client,
    repo: Repo,
    tasks: BackgroundTasks,
    body: ToggleIn | None = None,
) -> ActionOut:
    enabled = body.enabled if body else None
    return await _single(request, client, repo, tasks, "park", number, enabled)


@router.post("/ideas/{number}/approve", response_model=ActionOut)
async def approve(
    number: int,
    request: Request,
    client: Client,
    repo: Repo,
    tasks: BackgroundTasks,
    body: RejectIn | None = None,
) -> ActionOut:
    return await _single(
        request, client, repo, tasks, "approve", number, comment=body.comment if body else None
    )


@router.post("/ideas/{number}/reject", response_model=ActionOut)
async def reject(
    number: int,
    request: Request,
    client: Client,
    repo: Repo,
    tasks: BackgroundTasks,
    body: RejectIn | None = None,
) -> ActionOut:
    return await _single(
        request, client, repo, tasks, "reject", number, comment=body.comment if body else None
    )


@router.post("/ideas", response_model=CreatedOut, status_code=201)
async def add_idea(body: IdeaCreateIn, request: Request, client: Client, repo: Repo) -> CreatedOut:
    labels = ["idea", "auto-breakdown"] if body.auto_breakdown else ["idea"]
    try:
        created = await client.create_issue(body.title, body.body, labels)
        repo.add_audit(
            at=_clock(request).now(),
            actor=ACTOR,
            action="add",
            issue_number=created.number,
            previous_labels=[],
            previous_state="none",
        )
        repo.session.commit()
    except GithubAdminError as exc:
        repo.session.rollback()
        raise _http_error(exc) from None
    except BaseException:
        repo.session.rollback()
        raise
    board = await _board(client, created.number, "todo")
    return CreatedOut(
        number=created.number, url=created.url, labels=created.labels, board_synced=board
    )


@router.post("/tasks", response_model=CreatedOut, status_code=201)
async def add_task(body: TaskCreateIn, request: Request, client: Client, repo: Repo) -> CreatedOut:
    labels = ["feature", "needs-human"] if body.needs_human else ["feature"]
    try:
        created = await client.create_issue(body.title, body.body, labels)
        repo.add_audit(
            at=_clock(request).now(),
            actor=ACTOR,
            action="add-task",
            issue_number=created.number,
            previous_labels=[],
            previous_state="none",
        )
        repo.session.commit()
    except GithubAdminError as exc:
        repo.session.rollback()
        raise _http_error(exc) from None
    except BaseException:
        repo.session.rollback()
        raise
    board = await _board(client, created.number, "todo")
    return CreatedOut(
        number=created.number, url=created.url, labels=created.labels, board_synced=board
    )


def _task_out(t: AdminTask) -> TaskOut:
    return TaskOut(**vars(t))


@router.get("/tasks", response_model=TasksOut)
async def list_tasks(client: Client) -> TasksOut:
    try:
        tasks = await client.list_tasks()
    except GithubAdminError as exc:
        raise _http_error(exc) from None
    return TasksOut(tasks=[_task_out(t) for t in tasks])


CANCEL_COMMENT = "Cancelled from the Backlog page"


@router.post("/tasks/{number}/cancel", response_model=ActionOut)
async def cancel_task(
    number: int, request: Request, client: Client, repo: Repo, tasks: BackgroundTasks
) -> ActionOut:
    """Close a queued task (never delete); working or in-review tasks are refused."""
    try:
        queue = {t.number: t for t in await client.list_tasks()}
        task = queue.get(number)
        if task is None:
            raise HTTPException(status_code=404, detail="Not an open task")
        if task.status != "queued":
            raise HTTPException(status_code=409, detail="Task is already being worked on")
        before = await client.get_issue(number)
        await client.comment(number, CANCEL_COMMENT)
        await client.update_issue(number, {"state": "closed", "state_reason": "not_planned"})
        repo.add_audit(
            at=_clock(request).now(),
            actor=ACTOR,
            action="cancel",
            issue_number=number,
            previous_labels=before.labels,
            previous_state=before.state,
        )
        repo.session.commit()
    except GithubAdminError as exc:
        repo.session.rollback()
        raise _http_error(exc) from None
    except BaseException:
        repo.session.rollback()
        raise
    tasks.add_task(_sync_board_done, request.app.state.settings, number)
    return ActionOut(number=number, action="cancel", labels=before.labels, state="closed")


@router.patch("/ideas/{number}", response_model=ActionOut)
async def edit_idea(
    number: int, body: IdeaPatchIn, request: Request, client: Client, repo: Repo
) -> ActionOut:
    try:
        before = await client.get_issue(number)
        entry = repo.add_audit(
            at=_clock(request).now(),
            actor=ACTOR,
            action="edit",
            issue_number=number,
            previous_labels=before.labels,
            previous_state=before.state,
        )
        labels = list(before.labels)
        if body.epic is not None:
            labels = _with_label(labels, "epic", body.epic)
        if body.needs_human is not None:
            labels = _with_label(labels, "needs-human", body.needs_human)
        if labels != before.labels:
            await client.set_labels(number, labels)
        fields = {k: v for k, v in (("title", body.title), ("body", body.body)) if v is not None}
        if fields:
            await client.update_issue(number, fields)
        repo.session.commit()
    except GithubAdminError as exc:
        repo.session.rollback()
        raise _http_error(exc) from None
    except BaseException:
        repo.session.rollback()
        raise
    return ActionOut(
        number=number, action="edit", labels=labels, state=before.state, audit_id=entry.id
    )


@router.post("/undo", response_model=UndoOut)
async def undo(request: Request, client: Client, repo: Repo, body: UndoIn | None = None) -> UndoOut:
    """Revert the most recent undoable action (or the audit row named in the body): restore its
    previous labels (and reopen). A named row must be undoable, not yet undone, and the newest
    live action on its issue, so an Undo can never clobber a later change."""
    if body is not None and body.audit_id is not None:
        entry = repo.get_audit(body.audit_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="No such action to undo")
        if entry.action not in UNDOABLE_ACTIONS or entry.undone_at is not None:
            raise HTTPException(status_code=409, detail="That action cannot be undone")
        if repo.has_later_undoable_audit(entry.issue_number, entry.id):
            raise HTTPException(
                status_code=409, detail=f"#{entry.issue_number} changed since; nothing was undone"
            )
    else:
        entry = repo.latest_undoable_audit()
    if entry is None:
        raise HTTPException(status_code=404, detail="Nothing to undo")
    clock = _clock(request)
    board = True
    try:
        now = await client.get_issue(entry.issue_number)
        repo.mark_audit_undone(entry.id, clock.now())
        repo.add_audit(
            at=clock.now(),
            actor=ACTOR,
            action="undo",
            issue_number=entry.issue_number,
            previous_labels=now.labels,
            previous_state=now.state,
        )
        await client.set_labels(entry.issue_number, entry.previous_labels)
        if entry.previous_state == "open" and now.state == "closed":
            await client.update_issue(entry.issue_number, {"state": "open"})
        repo.session.commit()
    except GithubAdminError as exc:
        repo.session.rollback()
        raise _http_error(exc) from None
    except BaseException:
        repo.session.rollback()
        raise
    if entry.action in ("reject", "cancel"):
        board = await _board(client, entry.issue_number, "todo")
    return UndoOut(
        undone_audit_id=entry.id,
        action=entry.action,
        number=entry.issue_number,
        labels=entry.previous_labels,
        board_synced=board,
    )


@router.get("/audit", response_model=AuditListOut)
async def audit(client: Client, repo: Repo, limit: int = 50) -> AuditListOut:
    entries = repo.list_audit(max(1, min(limit, 200)))
    return AuditListOut(
        entries=[
            AuditOut(
                id=e.id,
                at=e.at.isoformat(),
                actor=e.actor,
                action=e.action,
                number=e.issue_number,
                previous_labels=e.previous_labels,
                undone=e.undone_at is not None,
            )
            for e in entries
        ]
    )
