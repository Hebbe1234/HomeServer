from collections import namedtuple
from datetime import UTC, datetime
from pathlib import Path

import pytest

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.server.collector import collect_metrics
from homeserver.sources.server.source import ServerHealthSource

Usage = namedtuple("Usage", "total used free")
NOW = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)


def _proc(tmp_path: Path) -> Path:
    (tmp_path / "meminfo").write_text(
        "MemTotal:       16000000 kB\nMemFree: 1 kB\nMemAvailable:    4000000 kB\n"
    )
    (tmp_path / "loadavg").write_text("0.52 0.40 0.31 1/234 5678\n")
    return tmp_path


def _usage(path: str) -> Usage:
    if path == "/missing":
        raise FileNotFoundError(path)
    return Usage(1000, 400, 600)


def test_collects_all_metrics(tmp_path: Path) -> None:
    m = collect_metrics(
        ["/", "/missing"], lambda: 12345, proc_dir=_proc(tmp_path), disk_usage=_usage
    )
    assert m == {
        "disks": [
            {"path": "/", "total_bytes": 1000, "used_bytes": 400, "free_bytes": 600},
            {"path": "/missing", "total_bytes": None, "used_bytes": None, "free_bytes": None},
        ],
        "memory": {"total_bytes": 16000000 * 1024, "available_bytes": 4000000 * 1024},
        "load": {"load1": 0.52, "load5": 0.40, "load15": 0.31},
        "database_size_bytes": 12345,
    }


def test_missing_proc_files_give_null_fields(tmp_path: Path) -> None:
    m = collect_metrics(["/"], lambda: None, proc_dir=tmp_path / "nope", disk_usage=_usage)
    assert m["memory"] == {"total_bytes": None, "available_bytes": None}
    assert m["load"] == {"load1": None, "load5": None, "load15": None}
    assert m["database_size_bytes"] is None


def test_garbage_proc_files_give_null_fields(tmp_path: Path) -> None:
    (tmp_path / "meminfo").write_text("nonsense\n")
    (tmp_path / "loadavg").write_text("x y\n")
    m = collect_metrics([], lambda: 1, proc_dir=tmp_path, disk_usage=_usage)
    assert m["memory"]["total_bytes"] is None
    assert m["load"]["load1"] is None


def test_failing_db_size_gives_null(tmp_path: Path) -> None:
    def boom() -> int:
        raise RuntimeError("db down")

    m = collect_metrics([], boom, proc_dir=tmp_path, disk_usage=_usage)
    assert m["database_size_bytes"] is None


async def test_source_stores_one_metrics_record() -> None:
    source = ServerHealthSource(["/"], lambda: 7, 5, 15, now=lambda: NOW)
    assert (source.name, source.interval_minutes, source.max_age_minutes) == ("server", 5, 15)
    [record] = await source.fetch()
    assert (record.source, record.kind) == ("server", "metrics")
    assert record.external_id == NOW.isoformat()
    assert record.observed_at == NOW
    assert record.payload["database_size_bytes"] == 7
    assert set(record.payload) == {"disks", "memory", "load", "database_size_bytes"}


def test_default_registry_always_has_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql+psycopg://x/y")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "55")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "12")
    monkeypatch.setenv("HOMESERVER_SERVER_HEALTH_INTERVAL_MINUTES", "7")
    registry = default_registry(Settings(_env_file=None))  # type: ignore[call-arg]
    [source] = [s for s in registry.all() if s.name == "server"]
    assert (source.interval_minutes, source.max_age_minutes) == (7, 15)
