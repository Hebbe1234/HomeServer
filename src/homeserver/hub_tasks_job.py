"""Hub-made Todoist tasks: the job that applies the reconciler's actions (docs/hub-tasks.md).

Every run fetches the open Todoist tasks, gathers the obligations of the enabled rules, asks the
pure `reconcile` what to do and applies it. Safety rules:
- dry run (the default) only logs the planned actions; nothing is written anywhere;
- a Todoist read error aborts the run and leaves all state unchanged;
- a task is recorded in `hub_task` right after it was made, and a task Todoist already has for a
  key (found by its `hub-key:` description line) is adopted instead of made again, so a lost
  answer or a failed commit never leads to a duplicate;
- errors are logged by type only, never with the token.
"""

import contextlib
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.obligations import (
    Action,
    Close,
    Create,
    HubTask,
    Obligation,
    backup_obligations,
    library_obligations,
    reconcile,
    source_failing_obligations,
)
from homeserver.queries import get_library, get_source_statuses
from homeserver.sources.base import Source
from homeserver.sources.todoist.client import (
    HUB_LABEL,
    TodoistTask,
    TodoistTaskGone,
    close_task,
    create_task,
    fetch_active_tasks,
    hub_key_line,
    hub_tasks_by_key,
)
from homeserver.store.db import OpenRepo
from homeserver.store.models import HubTaskRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 15.0


class TodoistPort(Protocol):
    """What the job needs from Todoist; a fake in tests."""

    async def open_tasks(self) -> list[TodoistTask]: ...

    async def create(
        self, content: str, description: str, due_date: str | None, project_id: str | None
    ) -> str: ...

    async def close(self, task_id: str) -> None: ...


class HttpTodoist:
    def __init__(self, token: str) -> None:
        self._token = token

    async def open_tasks(self) -> list[TodoistTask]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            return await fetch_active_tasks(client, self._token)

    async def create(
        self, content: str, description: str, due_date: str | None, project_id: str | None
    ) -> str:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            return await create_task(
                client,
                self._token,
                content,
                description,
                project_id=project_id,
                labels=[HUB_LABEL],
                due_date=due_date,
            )

    async def close(self, task_id: str) -> None:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            await close_task(client, self._token, task_id)


def _enabled_prefixes(settings: Settings) -> tuple[str, ...]:
    prefixes: list[str] = []
    if settings.hub_tasks_rule_library:
        prefixes += ["loan-due:", "reservation-ready:"]
    if settings.hub_tasks_rule_source_failing:
        prefixes.append("source-failing:")
    if settings.hub_tasks_rule_backup:
        prefixes.append("backup-old")
    return tuple(prefixes)


def gather_obligations(
    repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]
) -> list[Obligation]:
    """Obligations of the enabled rules only."""
    now = clock.now()
    result: list[Obligation] = []
    if settings.hub_tasks_rule_library:
        library = get_library(repo, settings, clock)
        if library is not None:
            today = now.astimezone(ZoneInfo(settings.timezone)).date()
            result += library_obligations(library.loans, library.reservations, today)
    if settings.hub_tasks_rule_source_failing:
        result += source_failing_obligations(get_source_statuses(repo, clock, sources), now)
    if settings.hub_tasks_rule_backup and settings.backup_dir:
        latest = repo.latest_record("server", "metrics")
        age = latest.payload.get("backup_age_minutes") if latest is not None else None
        result += backup_obligations(float(age) if isinstance(age, int | float) else None)
    return result


def _rows(repo: Repository, prefixes: tuple[str, ...]) -> list[HubTask]:
    rows = repo.session.scalars(select(HubTaskRow)).all()
    return [HubTask(r.key, r.todoist_task_id, r.state) for r in rows if r.key.startswith(prefixes)]


def _describe(action: Action) -> str:
    if isinstance(action, Create):
        return f"create {action.obligation.key!r}: {action.obligation.title}"
    if isinstance(action, Close):
        return f"close {action.key!r} (todoist task {action.todoist_task_id})"
    return f"snooze {action.key!r} (task deleted or closed by hand)"


def _upsert(repo: Repository, key: str, task_id: str | None, state: str, now: datetime) -> None:
    row = repo.session.scalars(select(HubTaskRow).where(HubTaskRow.key == key)).one_or_none()
    if row is None:
        row = HubTaskRow(key=key, todoist_task_id=task_id, state=state)
        repo.session.add(row)
    row.state = state
    if task_id is not None:
        row.todoist_task_id = task_id
    if state in ("closed", "snoozed"):
        row.closed_at = now
    repo.session.commit()


async def run_hub_tasks(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    sources: Sequence[Source],
    todoist: TodoistPort,
) -> list[Action]:
    """One reconcile run; returns the planned actions (applied unless dry run)."""
    prefixes = _enabled_prefixes(settings)
    if not prefixes:
        return []
    try:
        open_tasks = await todoist.open_tasks()
    except Exception as exc:
        logger.error("hub tasks: could not read Todoist (%s); nothing changed", type(exc).__name__)
        return []
    now = clock.now().astimezone(UTC)
    obligations = gather_obligations(repo, settings, clock, sources)
    by_key = hub_tasks_by_key(open_tasks)
    dry = settings.hub_tasks_dry_run

    rows = _rows(repo, prefixes)
    known = {r.key for r in rows}
    # A task Todoist already has for a key we have no row for was made by a run whose answer or
    # commit got lost: adopt it instead of making a second one.
    for o in obligations:
        if o.key not in known and o.key in by_key:
            task = by_key[o.key]
            logger.info("hub tasks: adopting todoist task %s for %r", task.id, o.key)
            if not dry:
                _upsert(repo, o.key, task.id, "created", now)
            rows.append(HubTask(o.key, task.id, "created"))
            known.add(o.key)

    actions = reconcile(obligations, [t.id for t in open_tasks], rows)
    if not actions:
        return actions
    if dry:
        for action in actions:
            logger.warning("hub tasks dry run, would %s", _describe(action))
        return actions

    project_id = settings.hub_tasks_project_id or None
    for action in actions:
        try:
            if isinstance(action, Create):
                o = action.obligation
                description = f"{o.description}\n\n{hub_key_line(o.key)}"
                due = o.due.isoformat() if o.due else None
                task_id = await todoist.create(o.title, description, due, project_id)
                logger.info("hub tasks: created %r as todoist task %s", o.key, task_id)
                _upsert(repo, o.key, task_id, "created", now)
            elif isinstance(action, Close):
                if action.todoist_task_id is not None:
                    # already gone in Todoist: it is closed as far as we care
                    with contextlib.suppress(TodoistTaskGone):
                        await todoist.close(action.todoist_task_id)
                logger.info("hub tasks: closed %r", action.key)
                _upsert(repo, action.key, None, "closed", now)
            else:
                logger.info("hub tasks: snoozed %r", action.key)
                _upsert(repo, action.key, None, "snoozed", now)
        except Exception as exc:
            repo.session.rollback()
            logger.error(
                "hub tasks: %s failed (%s); state unchanged", _describe(action), type(exc).__name__
            )
    return actions


def make_hub_tasks_job(
    settings: Settings,
    open_repo: OpenRepo,
    clock: Clock,
    sources: Callable[[], Sequence[Source]],
    todoist: TodoistPort | None = None,
) -> Callable[[], Awaitable[None]]:
    port = todoist
    if port is None and settings.todoist_token is not None:
        port = HttpTodoist(settings.todoist_token.get_secret_value())

    async def job() -> None:
        if not settings.hub_tasks_enabled or port is None:
            return
        try:
            with open_repo() as repo:
                await run_hub_tasks(repo, settings, clock, sources(), port)
        except Exception as exc:
            logger.error("hub tasks run failed (%s)", type(exc).__name__)

    return job
