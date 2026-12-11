from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class Completion:
    """A task that vanished from the active list. `completed_at` is timezone-aware UTC."""

    task_id: str
    content: str
    project_id: str
    labels: list[str]
    completed_at: datetime
    duration_minutes: int | None = None


def _minutes(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def completions_from_snapshots(
    snapshots: list[tuple[datetime, list[dict[str, Any]]]],
) -> list[Completion]:
    """Derive completions from consecutive task snapshots.

    A task present in snapshot N and absent in N+1 was completed at the observed_at of N+1, with
    its fields taken from N. A task that shows up again in any later snapshot (a recurring task
    resets instead of vanishing) is ignored. The first snapshot alone yields nothing. Input is
    sorted by observed_at; output is ordered by completion time, then task id.
    """
    ordered = sorted(((at.astimezone(UTC), tasks) for at, tasks in snapshots), key=lambda s: s[0])
    # Walk backwards keeping the ids seen in any later snapshot, so each snapshot is handled once.
    later: set[str] = set()
    completions: list[Completion] = []
    for n in range(len(ordered) - 1, 0, -1):
        later.update(t["id"] for t in ordered[n][1])
        completed_at = ordered[n][0]
        for t in ordered[n - 1][1]:
            if t["id"] not in later:
                completions.append(
                    Completion(
                        task_id=t["id"],
                        content=t.get("content", ""),
                        project_id=t.get("project_id", ""),
                        labels=list(t.get("labels", [])),
                        completed_at=completed_at,
                        duration_minutes=_minutes(t.get("duration_minutes")),
                    )
                )
    completions.sort(key=lambda c: (c.completed_at, c.task_id))
    return completions
