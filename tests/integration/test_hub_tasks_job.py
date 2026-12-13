import logging
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.core.config import Settings as _Settings
from homeserver.hub_tasks_job import make_hub_tasks_job, run_hub_tasks
from homeserver.obligations import Close, Create, Snooze
from homeserver.sources.base import Record
from homeserver.sources.todoist.client import TodoistTask, TodoistTaskGone, TodoistWriteError
from homeserver.store.models import HubTaskRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
SECRET = "tok-secret-123"  # noqa: S105 - fake


def Settings(**kw: Any) -> _Settings:
    kw.setdefault("hub_tasks_enabled", True)
    kw.setdefault("hub_tasks_dry_run", False)
    kw.setdefault("hub_tasks_rule_backup", True)
    kw.setdefault("backup_dir", "/backups")
    return _Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5, **kw)


class FakeTodoist:
    def __init__(self, tasks: list[TodoistTask] | None = None) -> None:
        self.tasks = tasks or []
        self.created: list[tuple[str, str, str | None, str | None]] = []
        self.closed: list[str] = []
        self.fail_read = False
        self.fail_create = False
        self.fail_close = False
        self.gone_on_close = False
        self._n = 100

    async def open_tasks(self) -> list[TodoistTask]:
        if self.fail_read:
            raise TodoistWriteError(f"HTTP 500 {SECRET}")
        return list(self.tasks)

    async def create(
        self, content: str, description: str, due_date: str | None, project_id: str | None
    ) -> str:
        if self.fail_create:
            raise TodoistWriteError("todoist create failed: HTTP 500")
        self._n += 1
        tid = str(self._n)
        self.created.append((content, description, due_date, project_id))
        self.tasks.append(
            TodoistTask(tid, content, due_date, 1, "p", ["hub"], description=description)
        )
        return tid

    async def close(self, task_id: str) -> None:
        if self.gone_on_close:
            raise TodoistTaskGone("gone")
        if self.fail_close:
            raise TodoistWriteError("todoist close failed: HTTP 500")
        self.closed.append(task_id)
        self.tasks = [t for t in self.tasks if t.id != task_id]


@pytest.fixture
def repo(session: Session) -> Repository:
    return Repository(session)


def _backup(repo: Repository, minutes: float) -> None:
    repo.upsert_record(Record("server", "metrics", "m", {"backup_age_minutes": minutes}, NOW))
    repo.session.commit()


def _rows(repo: Repository) -> dict[str, tuple[str | None, str]]:
    repo.session.expire_all()
    return {
        r.key: (r.todoist_task_id, r.state) for r in repo.session.scalars(select(HubTaskRow)).all()
    }


async def _run(repo: Repository, settings: Settings, fake: FakeTodoist) -> list[Any]:
    return await run_hub_tasks(repo, settings, FixedClock(NOW), [], fake)


async def test_dry_run_writes_nothing_and_logs_the_plan(
    repo: Repository, caplog: pytest.LogCaptureFixture
) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    with caplog.at_level(logging.WARNING):
        actions = await _run(repo, Settings(hub_tasks_dry_run=True), fake)
    assert [type(a) for a in actions] == [Create]
    assert fake.created == [] and fake.closed == []
    assert _rows(repo) == {}
    assert "would create 'backup-old'" in caplog.text


async def test_defaults_are_off_and_dry() -> None:
    s = _Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5)
    assert (s.hub_tasks_enabled, s.hub_tasks_dry_run) == (False, True)
    assert not (
        s.hub_tasks_rule_library or s.hub_tasks_rule_source_failing or s.hub_tasks_rule_backup
    )
    assert s.hub_tasks_project_id == "" and s.hub_tasks_minutes == 30


async def test_create_once_with_label_key_and_project(repo: Repository) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    settings = Settings(hub_tasks_project_id="p42")
    await _run(repo, settings, fake)
    await _run(repo, settings, fake)  # second run: nothing new
    assert len(fake.created) == 1
    content, description, _due, project = fake.created[0]
    assert content == "Backup er over 36 timer gammel"
    assert description.endswith("hub-key: backup-old") and project == "p42"
    assert _rows(repo) == {"backup-old": ("101", "created")}


async def test_closes_when_resolved(repo: Repository) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    await _run(repo, Settings(), fake)
    _backup(repo, 60)
    actions = await _run(repo, Settings(), fake)
    assert [type(a) for a in actions] == [Close]
    assert fake.closed == ["101"]
    assert _rows(repo)["backup-old"][1] == "closed"
    await _run(repo, Settings(), fake)  # closed stays closed
    assert len(fake.created) == 1


async def test_deleted_by_owner_is_snoozed_never_recreated(repo: Repository) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    await _run(repo, Settings(), fake)
    fake.tasks.clear()  # the owner deleted it
    actions = await _run(repo, Settings(), fake)
    assert [type(a) for a in actions] == [Snooze]
    await _run(repo, Settings(), fake)
    assert len(fake.created) == 1
    assert _rows(repo)["backup-old"][1] == "snoozed"


async def test_create_error_changes_nothing_and_retries_without_duplicate(
    repo: Repository, caplog: pytest.LogCaptureFixture
) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    fake.fail_create = True
    with caplog.at_level(logging.ERROR):
        await _run(repo, Settings(), fake)
    assert _rows(repo) == {} and fake.created == []
    fake.fail_create = False
    await _run(repo, Settings(), fake)
    assert len(fake.created) == 1


async def test_lost_commit_adopts_the_existing_todoist_task(repo: Repository) -> None:
    """Todoist made the task but we never recorded it: the next run must not make another."""
    _backup(repo, 40 * 60)
    fake = FakeTodoist(
        [TodoistTask("55", "x", None, 1, "p", ["hub"], description="n\nhub-key: backup-old")]
    )
    await _run(repo, Settings(), fake)
    assert fake.created == []
    assert _rows(repo) == {"backup-old": ("55", "created")}


async def test_read_error_leaves_everything_and_hides_token(
    repo: Repository, caplog: pytest.LogCaptureFixture
) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    fake.fail_read = True
    with caplog.at_level(logging.INFO):
        assert await _run(repo, Settings(), fake) == []
    assert _rows(repo) == {} and fake.created == []
    assert SECRET not in caplog.text


async def test_close_error_keeps_state_for_retry(repo: Repository) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    await _run(repo, Settings(), fake)
    _backup(repo, 60)
    fake.fail_close = True
    await _run(repo, Settings(), fake)
    assert _rows(repo)["backup-old"][1] == "created"
    fake.fail_close = False
    await _run(repo, Settings(), fake)
    assert _rows(repo)["backup-old"][1] == "closed"


async def test_close_of_task_already_gone_marks_closed(repo: Repository) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    await _run(repo, Settings(), fake)
    _backup(repo, 60)
    fake.gone_on_close = True
    await _run(repo, Settings(), fake)
    assert _rows(repo)["backup-old"][1] == "closed"


async def test_rules_are_switched_separately(repo: Repository) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()
    assert await _run(repo, Settings(hub_tasks_rule_backup=False), fake) == []
    assert fake.created == []


async def test_job_does_nothing_when_disabled(repo: Repository) -> None:
    _backup(repo, 40 * 60)
    fake = FakeTodoist()

    @contextmanager
    def open_repo() -> Any:
        yield repo

    off = make_hub_tasks_job(
        Settings(hub_tasks_enabled=False), open_repo, FixedClock(NOW), list, fake
    )
    await off()
    assert fake.created == []
    on = make_hub_tasks_job(Settings(), open_repo, FixedClock(NOW), list, fake)
    await on()
    assert len(fake.created) == 1
