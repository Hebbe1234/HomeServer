import shutil
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from homeserver.sources.agent_runs.source import AgentRunsSource
from homeserver.sources.base import run_source
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "agent_runs"


async def test_runs_stored_idempotently_and_unfinished_completed_later(
    session: Session, tmp_path: Path
) -> None:
    repo = Repository(session)
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    source = AgentRunsSource(tmp_path, 60, 240)

    await run_source(source, repo, FixedClock(NOW))
    rows = {r.external_id: r.payload for r in repo.list_records("agent_runs", "agent_run")}
    assert len(rows) == 8  # 5 agents + timeout + unfinished + marker-less
    assert rows["janitor|2026-12-08T12:00:01+00:00"]["exit_code"] == 124
    open_run = rows["autopilot|2026-12-08T14:00:01+00:00"]
    assert open_run["end"] is None and open_run["exit_code"] is None

    await run_source(source, repo, FixedClock(NOW))
    assert len(repo.list_records("agent_runs", "agent_run")) == 8

    (tmp_path / "run-20261208-140001.log.tmp").unlink()
    (tmp_path / "run-20261208-140001.log").write_text(
        "== 2026-12-08T14:00:01+00:00 start\n== 2026-12-08T14:30:00+00:00 exit 1\n"
    )
    await run_source(source, repo, FixedClock(NOW))
    rows = {r.external_id: r.payload for r in repo.list_records("agent_runs", "agent_run")}
    assert len(rows) == 8
    done = rows["autopilot|2026-12-08T14:00:01+00:00"]
    assert done["end"] == "2026-12-08T14:30:00+00:00" and done["exit_code"] == 1


async def test_missing_directory_is_idle_not_an_error(session: Session, tmp_path: Path) -> None:
    repo = Repository(session)
    await run_source(AgentRunsSource(tmp_path / "gone", 60, 240), repo, FixedClock(NOW))
    assert repo.list_records("agent_runs", "agent_run") == []
    status = repo.get_status("agent_runs")
    assert status is not None and status.last_error is None


async def test_skip_log_becomes_agent_skip_records_once(session: Session, tmp_path: Path) -> None:
    repo = Repository(session)
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    source = AgentRunsSource(tmp_path, 60, 240)

    await run_source(source, repo, FixedClock(NOW))
    await run_source(source, repo, FixedClock(NOW))
    rows = repo.list_records("agent_runs", "agent_skip")
    assert len(rows) == 4  # malformed lines ignored, re-poll adds nothing
    by_key = {r.external_id: r.payload for r in rows}
    assert by_key["autopilot|2026-12-09T10:00:02+00:00"] == {
        "agent": "autopilot",
        "at": "2026-12-09T10:00:02+00:00",
        "level": "red",
        "reason_class": "swap",
    }
    assert {p["reason_class"] for p in by_key.values()} == {"memory", "swap", "running"}
    assert len(repo.list_records("agent_runs", "agent_run")) == 8  # the log is not a run


async def test_missing_skip_log_is_not_a_failure(session: Session, tmp_path: Path) -> None:
    repo = Repository(session)
    await run_source(AgentRunsSource(tmp_path, 60, 240), repo, FixedClock(NOW))
    assert repo.list_records("agent_runs", "agent_skip") == []
    status = repo.get_status("agent_runs")
    assert status is not None and status.last_error is None
