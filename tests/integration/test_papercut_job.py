import json
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import respx
from pydantic import SecretStr
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.papercut_job import make_papercut_job
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)
BASE = "https://api.github.com/repos/o/r"


def _settings(token: bool = True) -> Settings:
    return Settings(
        database_url="postgresql://u@h/db",
        home_lat=55.7,
        home_lon=12.5,
        github_token=SecretStr("ghp_topsecret") if token else None,
        github_repo="o/r",
    )


def _open_repo(session: Session) -> Any:
    repo = Repository(session)

    @contextmanager
    def open_repo() -> Any:
        yield repo

    return open_repo


def _cut(repo: Repository, day: tuple[int, int, int], card: str = "weather") -> None:
    repo.add_papercut(
        f"{card} too small",
        "day",
        card,
        "tablet",
        "abc123",
        [{"card": card, "kind": "tap", "at": "x"}],
        datetime(*day, 10, tzinfo=UTC),
    )


def _mock_create() -> respx.Route:
    return respx.post(f"{BASE}/issues").mock(
        return_value=httpx.Response(
            201,
            json={
                "number": 900,
                "title": "t",
                "body": "",
                "state": "open",
                "html_url": "https://github.com/o/r/issues/900",
                "labels": [{"name": "papercut"}],
            },
        )
    )


@respx.mock
async def test_third_week_files_one_papercut_issue_and_rerun_does_not_duplicate(
    session: Session,
) -> None:
    repo = Repository(session)
    for day in ((2026, 11, 17), (2026, 12, 1), (2026, 12, 8)):
        _cut(repo, day)
    _cut(repo, (2026, 12, 8), "clock")  # a one-off cluster
    route = _mock_create()
    job = make_papercut_job(_settings(), _open_repo(session), FixedClock(NOW))
    await job()
    await job()
    assert route.call_count == 1
    sent = json.loads(route.calls[0].request.content)
    assert sent["labels"] == ["papercut"] and "auto-breakdown" not in sent["labels"]
    assert "day/weather" in sent["title"]
    assert "weather too small" in sent["body"] and "tablet" in sent["body"]
    assert "clock" not in sent["body"]
    assert repo.filed_papercut_clusters() == {"day/weather"}


@respx.mock
async def test_two_weeks_files_nothing(session: Session) -> None:
    repo = Repository(session)
    _cut(repo, (2026, 12, 1))
    _cut(repo, (2026, 12, 8))
    route = _mock_create()
    await make_papercut_job(_settings(), _open_repo(session), FixedClock(NOW))()
    assert route.call_count == 0


@respx.mock
async def test_github_failure_files_nothing_and_retries_next_run(
    session: Session, caplog: Any
) -> None:
    repo = Repository(session)
    for day in ((2026, 11, 17), (2026, 12, 1), (2026, 12, 8)):
        _cut(repo, day)
    respx.post(f"{BASE}/issues").mock(return_value=httpx.Response(500, text="ghp_topsecret"))
    job = make_papercut_job(_settings(), _open_repo(session), FixedClock(NOW))
    await job()
    assert repo.filed_papercut_clusters() == set()
    assert "ghp_topsecret" not in caplog.text
    respx.reset()
    route = _mock_create()
    await job()
    assert route.call_count == 1


async def test_without_token_the_job_does_nothing(session: Session) -> None:
    await make_papercut_job(_settings(False), _open_repo(session), FixedClock(NOW))()
