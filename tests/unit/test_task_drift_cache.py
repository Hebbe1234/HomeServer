"""The snapshot history is large (thousands of records), so only new snapshots are read."""

from datetime import datetime, timedelta
from typing import Any

from homeserver.queries import get_task_drift
from homeserver.sources.base import Record
from tests.helpers import FixedClock
from tests.unit.test_task_drift import SETTINGS, T0, _moves, _t


class Engine:
    pass


class CachingRepo:
    def __init__(self) -> None:
        self.records: list[Record] = []
        self.asked: list[datetime | None] = []
        self._engine = Engine()

    @property
    def session(self) -> Any:
        return self

    def get_bind(self) -> Engine:
        return self._engine

    def add(self, day: int, due: str) -> None:
        at = T0 + timedelta(days=day)
        record = Record("todoist", "task_snapshot", str(day), {"tasks": [_t("a", due)]}, at)
        self.records.append(record)

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        self.asked.append(since)
        return [r for r in self.records if since is None or r.observed_at >= since]


def _drift(repo: CachingRepo) -> Any:
    result = get_task_drift(repo, SETTINGS, FixedClock(T0 + timedelta(days=9)))  # type: ignore[arg-type]
    assert result is not None
    return result


def test_second_call_reads_only_from_the_last_snapshot_seen() -> None:
    repo = CachingRepo()
    repo.add(0, "2026-11-02")
    repo.add(1, "2026-11-05")
    assert _moves(_drift(repo), "a") == 1
    repo.add(2, "2026-11-09")

    result = _drift(repo)

    assert repo.asked == [None, T0]  # the newest is read again, older ones are not
    assert _moves(result, "a") == 2
    assert result.tasks[0].first_seen == T0
    assert _moves(_drift(repo), "a") == 2  # nothing new: the same answer, not counted twice


def test_history_is_reread_when_the_remembered_snapshot_is_gone() -> None:
    repo = CachingRepo()
    repo.add(0, "2026-11-02")
    repo.add(1, "2026-11-05")
    _drift(repo)
    repo.records.clear()
    repo.add(3, "2026-11-20")

    result = _drift(repo)

    assert _moves(result, "a") == 0
    assert result.tasks[0].first_seen == T0 + timedelta(days=3)


def test_the_latest_snapshot_is_reread_because_the_hub_edits_it_in_place() -> None:
    repo = CachingRepo()
    repo.add(0, "2026-11-02")
    repo.add(1, "2026-11-05")
    _drift(repo)
    last = repo.records[-1]
    repo.records[-1] = Record(
        last.source, last.kind, last.external_id, {"tasks": []}, last.observed_at
    )

    assert _drift(repo).tasks == []
