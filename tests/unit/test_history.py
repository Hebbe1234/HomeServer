import random
import time
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from homeserver.history import Completion, completions_from_snapshots

T0 = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def task(task_id: str, content: str = "c", project_id: str = "p", labels: list[str] | None = None):
    return {"id": task_id, "content": content, "project_id": project_id, "labels": labels or []}


def test_empty_and_single_snapshot_give_nothing() -> None:
    assert completions_from_snapshots([]) == []
    assert completions_from_snapshots([(T0, [task("x")])]) == []


def test_task_missing_from_next_snapshot_is_a_completion() -> None:
    t1 = T0 + timedelta(minutes=15)
    result = completions_from_snapshots(
        [
            (T0, [task("x", "Buy milk", "p1", ["home"]), task("y")]),
            (t1, [task("y")]),
        ]
    )
    assert result == [Completion("x", "Buy milk", "p1", ["home"], t1)]


def test_task_that_stays_gives_none() -> None:
    t1 = T0 + timedelta(minutes=15)
    assert completions_from_snapshots([(T0, [task("x")]), (t1, [task("x", "renamed")])]) == []


def test_task_that_reappears_later_is_ignored() -> None:
    snaps = [
        (T0 + timedelta(minutes=15 * i), t) for i, t in enumerate([[task("x")], [], [task("x")]])
    ]
    assert completions_from_snapshots(snaps) == []


def test_task_new_in_later_snapshot_is_not_a_completion() -> None:
    assert completions_from_snapshots([(T0, []), (T0 + timedelta(minutes=1), [task("x")])]) == []


def test_ordered_by_completion_time_then_id() -> None:
    t1, t2 = T0 + timedelta(minutes=15), T0 + timedelta(minutes=30)
    result = completions_from_snapshots(
        [(T0, [task("b"), task("a"), task("c")]), (t1, [task("c")]), (t2, [])]
    )
    assert [(c.task_id, c.completed_at) for c in result] == [("a", t1), ("b", t1), ("c", t2)]


def test_unsorted_input_is_ordered_by_observed_at() -> None:
    t1 = T0 + timedelta(minutes=15)
    result = completions_from_snapshots([(t1, []), (T0, [task("x")])])
    assert [c.task_id for c in result] == ["x"]


def test_tz_aware_datetimes_normalised_to_utc() -> None:
    plus2 = timezone(timedelta(hours=2))
    t1 = datetime(2026, 11, 22, 14, 15, tzinfo=plus2)  # 12:15 UTC
    result = completions_from_snapshots([(T0, [task("x")]), (t1, [])])
    assert result[0].completed_at == datetime(2026, 11, 22, 12, 15, tzinfo=UTC)
    assert result[0].completed_at.utcoffset() == timedelta(0)


def _reference(snapshots: list[tuple[datetime, list[dict[str, Any]]]]) -> list[Completion]:
    """The original quadratic implementation, kept as the oracle."""
    ordered = sorted(((at.astimezone(UTC), tasks) for at, tasks in snapshots), key=lambda s: s[0])
    ids = [{t["id"] for t in tasks} for _, tasks in ordered]
    completions: list[Completion] = []
    for n in range(len(ordered) - 1):
        later: set[str] = set().union(*ids[n + 1 :])
        for t in ordered[n][1]:
            if t["id"] not in later:
                completions.append(
                    Completion(
                        task_id=t["id"],
                        content=t.get("content", ""),
                        project_id=t.get("project_id", ""),
                        labels=list(t.get("labels", [])),
                        completed_at=ordered[n + 1][0],
                        duration_minutes=t.get("duration_minutes")
                        if isinstance(t.get("duration_minutes"), int)
                        else None,
                    )
                )
    completions.sort(key=lambda c: (c.completed_at, c.task_id))
    return completions


def _random_snapshots(
    rng: random.Random, count: int, tasks_per: int, pool: int
) -> list[tuple[datetime, list[dict[str, Any]]]]:
    snaps = []
    for n in range(count):
        ids = rng.sample(range(pool), min(tasks_per, pool))
        tasks = [task(f"t{i}", f"c{i}", f"p{i % 3}", [f"l{i % 2}"]) for i in ids]
        snaps.append((T0 + timedelta(minutes=15 * n), tasks))
    rng.shuffle(snaps)  # input order must not matter
    return snaps


def test_completions_unchanged_on_random_snapshots() -> None:
    for seed in range(50):
        rng = random.Random(seed)  # noqa: S311 - seeded test data
        snaps = _random_snapshots(rng, rng.randint(0, 25), rng.randint(0, 12), rng.randint(1, 30))
        assert completions_from_snapshots(snaps) == _reference(snaps), seed


def test_completions_scale_linearly() -> None:
    snaps = _random_snapshots(random.Random(1), 3000, 100, 3000)  # noqa: S311
    started = time.perf_counter()
    result = completions_from_snapshots(snaps)
    elapsed = time.perf_counter() - started
    assert result  # the data does produce completions
    assert elapsed < 2.0, f"{elapsed:.2f}s"
