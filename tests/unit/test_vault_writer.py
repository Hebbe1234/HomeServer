import contextlib
import os
from datetime import UTC, date, datetime
from pathlib import Path

from homeserver.core.config import Settings
from homeserver.core.scheduler import build_scheduler
from homeserver.sources.base import SourceRegistry
from homeserver.vault.__main__ import main as vault_main
from homeserver.vault.writer import (
    STOP_DISK_LOW,
    SyncResult,
    backfill_days,
    day_path,
    make_vault_job,
    run_record,
    stop_message,
    sync_days,
    write_if_changed,
)

TODAY = date(2026, 12, 4)


def text_for(day: date) -> str | None:
    return f"# {day}\n"


def run(root: Path, days: list[date], render=text_for, free: int = 10**12, **kw):  # type: ignore[no-untyped-def]
    return sync_days(root, days, render, today=TODAY, min_free_bytes=1000, free=lambda: free, **kw)


def test_layout_is_year_month_day(tmp_path: Path) -> None:
    assert day_path(tmp_path, date(2026, 12, 1)) == tmp_path / "2026" / "12" / "2026-12-01.md"


def test_second_run_changes_nothing(tmp_path: Path) -> None:
    days = [date(2026, 12, 2), date(2026, 12, 3)]
    first = run(tmp_path, days)
    stamps = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*.md")}
    second = run(tmp_path, days)
    assert first.written == days and second.written == [] and second.unchanged == 2
    assert {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*.md")} == stamps


def test_changed_content_is_rewritten(tmp_path: Path) -> None:
    run(tmp_path, [date(2026, 12, 3)])
    result = run(tmp_path, [date(2026, 12, 3)], render=lambda d: "new\n")
    assert result.written == [date(2026, 12, 3)]
    assert day_path(tmp_path, date(2026, 12, 3)).read_text() == "new\n"


def test_write_is_atomic_and_leaves_no_temp_file(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "a" / "b.md"
    assert write_if_changed(path, "one\n") is True
    assert write_if_changed(path, "one\n") is False

    def boom(src: object, dst: object) -> None:
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", boom)
    with contextlib.suppress(OSError):
        write_if_changed(path, "two\n")
    assert path.read_text() == "one\n"  # the old file is intact
    assert [p.name for p in path.parent.iterdir()] == ["b.md"]


def test_incomplete_days_and_empty_days_are_skipped(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        [date(2026, 12, 2), date(2026, 12, 3), TODAY, date(2026, 12, 5)],
        render=lambda d: None if d == date(2026, 12, 2) else "x\n",
    )
    assert result.incomplete == 2 and result.empty == 1
    assert [p.name for p in tmp_path.rglob("*.md")] == ["2026-12-03.md"]


def test_disk_guard_stops_writing_with_a_logged_reason(tmp_path: Path, caplog) -> None:  # type: ignore[no-untyped-def]
    with caplog.at_level("WARNING"):
        result = run(tmp_path, [date(2026, 12, 2), date(2026, 12, 3)], free=10)
    assert result.stopped == STOP_DISK_LOW and not list(tmp_path.rglob("*.md"))
    assert "below the" in caplog.text


def test_guard_does_not_block_unchanged_days(tmp_path: Path) -> None:
    run(tmp_path, [date(2026, 12, 3)])
    result = run(tmp_path, [date(2026, 12, 3)], free=10)
    assert result.stopped is None and result.unchanged == 1


def test_backfill_is_resumable(tmp_path: Path) -> None:
    days = backfill_days(TODAY, 5)
    assert len(days) == 5 and days[0] == date(2026, 11, 29) and days[-1] == date(2026, 12, 3)
    rendered: list[date] = []

    def render(d: date) -> str:
        rendered.append(d)
        return "x\n"

    def sync(free_now: int, ok_writes: int | None = None) -> SyncResult:
        # Disk is fine for the first `ok_writes` renders, then low.
        def free() -> int:
            return free_now if ok_writes is None or len(rendered) <= ok_writes else 10

        return sync_days(
            tmp_path, days, render, today=TODAY, min_free_bytes=1000, free=free, skip_existing=True
        )

    first = sync(10**12, ok_writes=2)
    assert len(first.written) == 2 and first.stopped == STOP_DISK_LOW
    rendered.clear()
    second = sync(10**12)
    assert second.existing == 2 and len(second.written) == 3 and second.stopped is None
    assert len(rendered) == 3  # the finished days were not rendered again


def test_vault_job_is_registered_daily_at_local_time() -> None:
    async def job() -> None:
        pass

    class C:
        def now(self) -> datetime:
            return datetime.now(UTC)

    sched = build_scheduler(
        SourceRegistry(),
        lambda: None,  # type: ignore[arg-type, return-value]
        C(),
        local_daily=[("vault", job, 1, 0)],
        timezone="Europe/Copenhagen",
    )
    found = sched.get_job("vault")
    assert found is not None
    assert {f.name: str(f) for f in found.trigger.fields}["hour"] == "1"


def test_job_is_off_when_vault_dir_is_unset_or_blank() -> None:
    s = Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5, vault_dir="")
    assert s.vault_dir is None


def test_backfill_command_needs_vault_dir(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "55.7")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "12.5")
    monkeypatch.delenv("HOMESERVER_VAULT_DIR", raising=False)
    from homeserver.core.config import get_settings

    get_settings.cache_clear()
    assert vault_main(["backfill", "--days", "3"]) == 2


def test_run_record_has_counts_only() -> None:
    result = SyncResult(written=[date(2026, 12, 3)], unchanged=2)
    rec = run_record(date(2026, 12, 3), result, 41, datetime(2026, 12, 4, tzinfo=UTC))
    assert (rec.source, rec.kind, rec.external_id) == ("vault", "run", "2026-12-03")
    assert rec.payload == {
        "day": "2026-12-03",
        "written": 1,
        "unchanged": 2,
        "files": 41,
        "stopped": None,
    }


def test_disk_stop_is_an_error_message() -> None:
    assert stop_message(SyncResult()) is None
    assert "disk" in (stop_message(SyncResult(stopped=STOP_DISK_LOW)) or "")


class FakeRepo:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.session = self

    def commit(self) -> None:
        self.calls.append(("commit", None))

    def upsert_record(self, r: object) -> None:
        self.calls.append(("record", r))

    def mark_success(self, source: str, at: object) -> None:
        self.calls.append(("success", source))

    def mark_error(self, source: str, at: object, error: str) -> None:
        self.calls.append(("error", error))

    def __enter__(self) -> "FakeRepo":
        return self

    def __exit__(self, *a: object) -> None:
        return None


def test_job_failure_marks_the_source_error(tmp_path: Path) -> None:
    import asyncio

    repo = FakeRepo()

    class C:
        def now(self) -> datetime:
            return datetime(2026, 12, 4, 1, tzinfo=UTC)

    # No render data source: open_repo raising makes the nightly run fail.
    calls = {"n": 0}

    def open_repo():  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("db down")
        return repo

    s = Settings(
        database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5, vault_dir=str(tmp_path)
    )
    asyncio.run(make_vault_job(s, open_repo, C())())  # type: ignore[arg-type]
    assert ("error", "db down") in repo.calls and ("commit", None) in repo.calls
