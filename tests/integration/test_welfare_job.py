import logging
import subprocess
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from homeserver.core.config import Settings as _Settings
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from homeserver.welfare_job import check, notify

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def Settings(**kw: Any) -> _Settings:
    kw.setdefault("welfare_enabled", True)
    return _Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5, **kw)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.t = now

    def now(self) -> datetime:
        return self.t


class FakeRun:
    def __init__(self, code: int = 0, boom: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.code, self.boom = code, boom

    def __call__(self, args: list[str], **kw: Any) -> "subprocess.CompletedProcess[str]":
        self.calls.append({"args": args, **kw})
        if self.boom:
            raise OSError("no bash")
        return subprocess.CompletedProcess(args, self.code, "", "")


def seed(repo: Repository, hours_ago: float) -> None:
    repo.upsert_record(Record("checkin", "checkin", "d", {}, T0 - timedelta(hours=hours_ago)))


def live(**kw: Any) -> _Settings:
    return Settings(welfare_dry_run=False, welfare_notify_cmd="echo hi", **kw)


def test_alert_runs_command_once_per_episode_across_restarts(session: Session) -> None:
    repo = Repository(session)
    seed(repo, 40)
    run = FakeRun()
    s = live()
    assert check(repo, s, Clock(T0), run) == ("nudge",)
    assert check(repo, s, Clock(T0 + timedelta(hours=1)), run) == ()
    # "restart": a fresh Repository over the same database sees the persisted state
    later = Clock(T0 + timedelta(hours=13))
    assert check(Repository(session), s, later, run) == ("alert",)
    assert check(Repository(session), s, Clock(T0 + timedelta(hours=14)), run) == ()
    assert [c["env"]["WELFARE_MESSAGE"][:25] for c in run.calls] == [
        "HomeServer welfare: no si",
        "HomeServer welfare ALERT:",
    ]
    assert run.calls[0]["args"] == ["bash", "-c", "echo hi"]
    row = Repository(session).get_welfare_state()
    assert row is not None and row.level == "alert" and row.alerted_at is not None


def test_dry_run_never_runs_the_command(session: Session, caplog: pytest.LogCaptureFixture) -> None:
    repo = Repository(session)
    seed(repo, 40)
    run = FakeRun()
    with caplog.at_level(logging.WARNING):
        assert check(repo, Settings(welfare_notify_cmd="echo hi"), Clock(T0), run) == ("nudge",)
    assert run.calls == []
    assert "dry run" in caplog.text


def test_fresh_sign_resets_state(session: Session) -> None:
    repo = Repository(session)
    seed(repo, 40)
    check(repo, live(), Clock(T0), FakeRun())
    repo.upsert_record(Record("welfare", "im_fine", "x", {}, T0 + timedelta(hours=1)))
    check(repo, live(), Clock(T0 + timedelta(hours=2)), FakeRun())
    row = repo.get_welfare_state()
    assert row is not None and row.level == "ok" and row.nudged_at is None


@pytest.mark.parametrize("run", [FakeRun(code=3), FakeRun(boom=True)])
def test_failing_command_is_swallowed(run: FakeRun) -> None:
    assert notify(live(), "alert", run) is False
    assert len(run.calls) == 1


def test_notify_success_and_empty_command() -> None:
    assert notify(live(), "nudge", FakeRun()) is True
    run = FakeRun()
    assert notify(Settings(welfare_dry_run=False), "nudge", run) is False
    assert run.calls == []


def test_disabled_does_nothing(session: Session) -> None:
    repo = Repository(session)
    seed(repo, 400)
    assert check(repo, Settings(welfare_enabled=False), Clock(T0), FakeRun()) == ()
