import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from homeserver.main import _claude_usage_state_reader
from homeserver.sources.base import run_source
from homeserver.sources.claude_usage.source import ClaudeUsageSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 25, 15, 0, tzinfo=UTC)


def _line(ts: str, mid: str, out: int = 10) -> str:
    return json.dumps(
        {
            "type": "assistant",
            "timestamp": ts,
            "requestId": "r" + mid,
            "message": {
                "id": mid,
                "model": "claude-opus",
                "usage": {
                    "input_tokens": 1,
                    "output_tokens": out,
                    "cache_read_input_tokens": 100,
                    "cache_creation_input_tokens": 5,
                },
            },
        }
    )


class _Ctx:
    def __init__(self, repo: Repository) -> None:
        self._repo = repo

    def __enter__(self) -> Repository:
        return self._repo

    def __exit__(self, *args: object) -> None:
        return None


def _source(repo: Repository, directory: Path) -> ClaudeUsageSource:
    reader = _claude_usage_state_reader(lambda: _Ctx(repo))
    return ClaudeUsageSource(directory, reader, 10, 120, now=lambda: NOW)


def _write(path: Path, lines: list[str], mode: str = "w") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open(mode) as fh:
        fh.write("".join(line + "\n" for line in lines))


async def test_hourly_records_idempotent_and_incremental(session: Session, tmp_path: Path) -> None:
    repo = Repository(session)
    f = tmp_path / "-home-x-Proj" / "s1.jsonl"
    _write(f, [_line("2026-11-25T14:05:00Z", "a"), _line("2026-11-25T14:40:00Z", "b")])
    _write(
        tmp_path / "-home-x-Other" / "s2.jsonl",
        [_line("2026-11-25T15:01:00Z", "c", out=7)],
    )
    source = _source(repo, tmp_path)

    await run_source(source, repo, FixedClock(NOW))
    rows = {r.external_id: r.payload for r in repo.list_records("claude_usage", "usage_hour")}
    assert set(rows) == {
        "2026-11-25T14|claude-opus|Proj",
        "2026-11-25T15|claude-opus|Other",
    }
    p = rows["2026-11-25T14|claude-opus|Proj"]
    assert (p["input_tokens"], p["output_tokens"], p["cache_read_tokens"]) == (2, 20, 200)
    assert (p["cache_write_tokens"], p["message_count"]) == (10, 2)
    assert len(repo.list_records("claude_usage", "usage_offset")) == 2

    await run_source(source, repo, FixedClock(NOW))  # nothing new: nothing changes
    again = {r.external_id: r.payload for r in repo.list_records("claude_usage", "usage_hour")}
    assert again == rows

    _write(f, [_line("2026-11-25T14:50:00Z", "d", out=5)], mode="a")
    await run_source(_source(repo, tmp_path), repo, FixedClock(NOW))  # fresh source = restart
    p = repo.list_records("claude_usage", "usage_hour")
    got = {r.external_id: r.payload for r in p}["2026-11-25T14|claude-opus|Proj"]
    assert (got["output_tokens"], got["message_count"]) == (25, 3)
    status = repo.get_status("claude_usage")
    assert status is not None and status.last_error is None


async def test_missing_directory_is_a_recorded_failure(session: Session, tmp_path: Path) -> None:
    repo = Repository(session)
    source = _source(repo, tmp_path / "gone")
    await run_source(source, repo, FixedClock(NOW))
    status = repo.get_status("claude_usage")
    assert status is not None and status.last_error is not None
    assert "not found" in status.last_error
