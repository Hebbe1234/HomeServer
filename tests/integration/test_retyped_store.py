import json
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.retyped import Pattern
from homeserver.retyped_job import make_retyped_job
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 1, 28, 12, 0, tzinfo=UTC)
TEXT = "make it work on the phone too, with the new layout"


def _pattern(count: int = 3, fp: str = "fp1", quote: str = TEXT) -> Pattern:
    return Pattern(fp, count, NOW - timedelta(days=15), NOW - timedelta(days=1), (quote,))


def test_upsert_inserts_new_pattern_with_draft_from_first_quote(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_retyped([_pattern()], NOW)
    [row] = repo.list_retyped()
    assert (row.fingerprint, row.count, row.status) == ("fp1", 3, "new")
    assert row.quotes == [TEXT]
    assert row.draft_text == TEXT


def test_rerun_updates_numbers_but_keeps_status_and_draft(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_retyped([_pattern()], NOW)
    pid = repo.list_retyped()[0].id
    assert repo.set_retyped_draft(pid, "Always support phones.", NOW)
    assert repo.set_retyped_status(pid, "accepted", NOW)
    repo.upsert_retyped([_pattern(count=5)], NOW + timedelta(days=7))
    [row] = repo.list_retyped()
    assert (row.count, row.status, row.draft_text) == (5, "accepted", "Always support phones.")
    assert row.updated_at == NOW + timedelta(days=7)


def test_dismissed_pattern_is_never_reset_or_changed(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_retyped([_pattern()], NOW)
    pid = repo.list_retyped()[0].id
    repo.set_retyped_status(pid, "dismissed", NOW)
    repo.upsert_retyped([_pattern(count=9)], NOW + timedelta(days=7))
    [row] = repo.list_retyped()
    assert (row.status, row.count) == ("dismissed", 3)
    assert repo.list_retyped("new") == []
    assert [r.id for r in repo.list_retyped("dismissed")] == [pid]


def test_status_and_draft_on_unknown_id_and_bad_status(session: Session) -> None:
    repo = Repository(session)
    assert repo.set_retyped_status(999999, "accepted", NOW) is False
    assert repo.set_retyped_draft(999999, "x", NOW) is False
    assert repo.get_retyped(999999) is None
    repo.upsert_retyped([_pattern()], NOW)
    with pytest.raises(ValueError):
        repo.set_retyped_status(repo.list_retyped()[0].id, "bogus", NOW)


def _settings(root: Path | None, enabled: bool) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.7,
        home_lon=12.5,
        claude_usage_dir=str(root) if root else None,
        retyped_enabled=enabled,
    )


def _open_repo(session: Session) -> Any:
    repo = Repository(session)

    @contextmanager
    def open_repo() -> Any:
        yield repo

    return open_repo


def _transcripts(root: Path) -> None:
    d = root / "-home-user-HomeServer"
    d.mkdir(parents=True)
    lines = []
    for days_ago in (1, 8, 15):
        ts = (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")
        lines.append(
            json.dumps(
                {
                    "type": "user",
                    "timestamp": ts,
                    "sessionId": f"s{days_ago}",
                    "message": {"role": "user", "content": TEXT},
                }
            )
        )
    (d / "s.jsonl").write_text("\n".join(lines) + "\n")


async def test_job_stores_pattern_and_rerun_does_not_duplicate(
    session: Session, tmp_path: Path
) -> None:
    _transcripts(tmp_path)
    job = make_retyped_job(_settings(tmp_path, True), _open_repo(session), FixedClock(NOW))
    await job()
    await job()
    [row] = Repository(session).list_retyped()
    assert (row.count, row.status, row.quotes) == (3, "new", [TEXT])


async def test_flag_off_does_not_touch_the_transcript_directory(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _transcripts(tmp_path)

    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("transcripts were touched")

    monkeypatch.setattr("homeserver.retyped_job.iter_user_prompts", boom)
    monkeypatch.setattr(Path, "glob", boom)
    monkeypatch.setattr(Path, "is_dir", boom)
    job = make_retyped_job(_settings(tmp_path, False), _open_repo(session), FixedClock(NOW))
    await job()
    assert Repository(session).list_retyped() == []


async def test_missing_directory_or_unset_is_a_noop(session: Session, tmp_path: Path) -> None:
    for root in (tmp_path / "gone", None):
        job = make_retyped_job(_settings(root, True), _open_repo(session), FixedClock(NOW))
        await job()
    assert Repository(session).list_retyped() == []
