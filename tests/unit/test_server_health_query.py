from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from homeserver.core.config import Settings
from homeserver.queries import get_server_health
from homeserver.sources.base import Record, SourceStatus
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
GB = 1_000_000_000


def metrics(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "disks": [
            {"path": "/", "total_bytes": 100 * GB, "used_bytes": 50 * GB, "free_bytes": 50 * GB}
        ],
        "memory": {"total_bytes": 8 * GB, "available_bytes": 4 * GB},
        "load": {"load1": 0.1, "load5": 0.1, "load15": 0.1},
        "database_size_bytes": 1000,
        "backup_age_minutes": 60.0,
    }
    base.update(over)
    return base


class Repo:
    def __init__(
        self,
        payload: dict[str, Any] | None,
        statuses: dict[str, SourceStatus] | None = None,
        observed: datetime = NOW,
    ) -> None:
        self._payload = payload
        self._statuses = statuses or {}
        self._observed = observed

    def latest_record(self, source: str, kind: str) -> Record | None:
        if self._payload is None:
            return None
        return Record("server", "metrics", "x", self._payload, self._observed)

    def get_status(self, source: str) -> SourceStatus | None:
        return self._statuses.get(source)


class Src:
    def __init__(self, name: str, max_age_minutes: int = 45) -> None:
        self.name = name
        self.interval_minutes = 15
        self.max_age_minutes = max_age_minutes


def settings() -> Settings:
    return Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)


def run(repo: Repo, sources: list[Src] | None = None):  # type: ignore[no-untyped-def]
    return get_server_health(repo, settings(), FixedClock(NOW), sources or [])  # type: ignore[arg-type]


def levels(result) -> dict[str, str]:  # type: ignore[no-untyped-def]
    return {p.check: p.level for p in result.problems}


def test_no_metrics_is_warn_not_none() -> None:
    result = run(Repo(None))
    assert result.status == "warn"
    assert [p.message for p in result.problems] == ["no metrics yet"]
    assert result.metrics is None and result.as_of is None


def test_all_good_is_ok() -> None:
    result = run(Repo(metrics()))
    assert result.status == "ok" and result.problems == [] and result.stale is False
    assert result.as_of == NOW


@pytest.mark.parametrize(
    ("used", "expected"),
    [(84, None), (85, "warn"), (94, "warn"), (95, "critical")],
)
def test_disk_thresholds(used: int, expected: str | None) -> None:
    disks = [{"path": "/", "total_bytes": 100, "used_bytes": used, "free_bytes": 100 - used}]
    result = run(Repo(metrics(disks=disks)))
    assert levels(result).get("disk:/") == expected
    assert result.status == (expected or "ok")


def test_disk_message_has_percentage() -> None:
    disks = [{"path": "/data", "total_bytes": 100, "used_bytes": 91, "free_bytes": 9}]
    (problem,) = run(Repo(metrics(disks=disks))).problems
    assert problem.message == "Disk /data 91% full"


def test_unreadable_disk_is_ignored() -> None:
    disks = [{"path": "/x", "total_bytes": None, "used_bytes": None, "free_bytes": None}]
    assert run(Repo(metrics(disks=disks))).status == "ok"


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(36 * 60, None), (36 * 60 + 1, "warn"), (72 * 60, "warn"), (72 * 60 + 1, "critical")],
)
def test_backup_thresholds(minutes: float, expected: str | None) -> None:
    assert levels(run(Repo(metrics(backup_age_minutes=minutes)))).get("backup") == expected


def test_missing_backup_warns_when_dir_configured() -> None:
    assert levels(run(Repo(metrics(backup_age_minutes=None)))).get("backup") == "warn"


def test_memory_low_warns_at_boundary() -> None:
    low = metrics(memory={"total_bytes": 1000, "available_bytes": 99})
    edge = metrics(memory={"total_bytes": 1000, "available_bytes": 100})
    assert levels(run(Repo(low))).get("memory") == "warn"
    assert "memory" not in levels(run(Repo(edge)))


def test_stale_metrics_warn() -> None:
    old = NOW - timedelta(minutes=16)
    result = run(Repo(metrics(), observed=old))
    assert result.stale is True
    assert levels(result) == {"metrics": "warn"}


def test_stale_source_adds_warn_naming_it_and_server_source_not_duplicated() -> None:
    ok = SourceStatus("weather", NOW - timedelta(minutes=5), None, NOW)
    result = run(
        Repo(metrics(), {"weather": ok}),
        [Src("weather"), Src("todoist"), Src("server", 15)],
    )
    assert levels(result) == {"source:todoist": "warn"}
    assert "todoist" in result.problems[0].message


def test_status_is_worst_level() -> None:
    disks = [{"path": "/", "total_bytes": 100, "used_bytes": 99, "free_bytes": 1}]
    result = run(Repo(metrics(disks=disks, backup_age_minutes=None)))
    assert result.status == "critical"
    assert {p.level for p in result.problems} == {"warn", "critical"}


class ArchiveRepo(Repo):
    def __init__(self, stopped: str | None) -> None:
        super().__init__(metrics())
        self._stopped = stopped

    def latest_record(self, source: str, kind: str) -> Record | None:
        if kind == "archive_run":
            return Record(source, kind, "last", {"stopped": self._stopped}, NOW)
        return super().latest_record(source, kind)


@pytest.mark.parametrize(
    ("stopped", "message"),
    [
        ("disk_low", "Archive stopped: free disk space is low"),
        ("size_cap", "Archive stopped: size cap reached"),
    ],
)
def test_archive_guard_stop_is_a_warning(stopped: str, message: str) -> None:
    result = run(ArchiveRepo(stopped))
    assert result.status == "warn"
    assert [(p.check, p.message) for p in result.problems] == [("archive", message)]


@pytest.mark.parametrize("stopped", [None, "run_cap"])
def test_archive_normal_run_is_not_a_problem(stopped: str | None) -> None:
    assert run(ArchiveRepo(stopped)).problems == []
