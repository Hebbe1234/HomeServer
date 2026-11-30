"""Welfare watch: signs of life and the ok / nudge / alert state machine.

`last_signs_of_life` collects, per signal, the latest time the owner did something the hub can see.
`evaluate` is pure: from those timestamps, the previous state and the clock it returns the next
state and the actions to take. The caller stores the state and carries out the actions.

Rules: silence is counted from the freshest of all signals, the end of the latest away window and
the end of a snooze, so returning from a trip does not nudge at once. While an away window covers
now or a snooze runs the state is `ok`. After `welfare_nudge_after_hours` of silence `ok` becomes
`nudge`; `welfare_alert_after_hours` after the nudge it becomes `alert`. Each action is returned
once per episode (an episode ends when the state returns to `ok`). No data at all is not alarming.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from homeserver.away import AwayWindow
from homeserver.core.config import Settings
from homeserver.history import completions_from_snapshots
from homeserver.presence import owner_changes
from homeserver.store.repo import Repository

Level = Literal["ok", "nudge", "alert"]
Action = Literal["nudge", "alert"]

SIGNALS = ("presence", "todoist", "checkin", "github", "claude_usage", "garmin", "im_fine")
IM_FINE_SOURCE = "welfare"
IM_FINE_KIND = "im_fine"


@dataclass(frozen=True)
class WelfareState:
    level: Level = "ok"
    nudged_at: datetime | None = None
    alerted_at: datetime | None = None


@dataclass(frozen=True)
class Evaluation:
    state: WelfareState
    actions: tuple[Action, ...]


def _latest(*moments: datetime | None) -> datetime | None:
    found = [m for m in moments if m is not None]
    return max(found) if found else None


def _latest_at(repo: Repository, source: str, kind: str) -> datetime | None:
    record = repo.latest_record(source, kind)
    return record.observed_at if record else None


def _todoist(repo: Repository, since: datetime) -> datetime | None:
    recorded = [r.observed_at for r in repo.list_records("todoist", "task_completed", since)]
    snapshots = [
        (r.observed_at, list(r.payload["tasks"]))
        for r in repo.list_records("todoist", "task_snapshot", since)
    ]
    derived = [c.completed_at for c in completions_from_snapshots(snapshots)]
    return _latest(*recorded, *derived)


def _github(repo: Repository, since: datetime) -> datetime | None:
    merged = [
        r.observed_at
        for r in repo.list_records("github", "dev_activity", since)
        if int(r.payload.get("merged_24h") or 0) > 0
    ]
    return _latest(*merged)


def _garmin(repo: Repository, since: datetime) -> datetime | None:
    walked = [
        r.observed_at
        for r in repo.list_records("garmin", "daily_summary", since)
        if int(r.payload.get("steps") or 0) > 0
    ]
    return _latest(_latest_at(repo, "garmin", "activity"), *walked)


def last_signs_of_life(
    repo: Repository, settings: Settings, now: datetime
) -> dict[str, datetime | None]:
    """Latest timestamp per signal; None where the source has nothing (or is not configured)."""
    horizon = now - timedelta(days=settings.away_lookback_days)
    presence = [c.at for c in owner_changes(repo, settings, horizon)]
    recent = now - timedelta(
        hours=settings.welfare_nudge_after_hours + settings.welfare_alert_after_hours + 24
    )
    return {
        "presence": _latest(*presence),
        "todoist": _todoist(repo, recent),
        "checkin": _latest_at(repo, "checkin", "checkin"),
        "github": _github(repo, horizon),
        "claude_usage": _latest_at(repo, "claude_usage", "usage_hour"),
        "garmin": _garmin(repo, horizon),
        "im_fine": _latest_at(repo, IM_FINE_SOURCE, IM_FINE_KIND),
    }


def evaluate(
    signals: Mapping[str, datetime | None],
    state: WelfareState,
    now: datetime,
    settings: Settings,
    away_windows: Sequence[AwayWindow],
    snooze_until: datetime | None,
) -> Evaluation:
    """Next state and actions; pure, so every transition can be tested with a fake clock."""
    ok = Evaluation(WelfareState(), ())
    if not settings.welfare_enabled:
        return ok
    if snooze_until is not None and now < snooze_until:
        return ok
    if any(w.start <= now < w.end for w in away_windows):
        return ok
    ended = [w.end for w in away_windows if w.end <= now]
    snoozed = snooze_until if snooze_until is not None and snooze_until <= now else None
    last = _latest(*signals.values(), *ended, snoozed)
    if last is None or now - last < timedelta(hours=settings.welfare_nudge_after_hours):
        return ok
    if state.level == "ok":
        return Evaluation(WelfareState("nudge", nudged_at=now), ("nudge",))
    nudged_at = state.nudged_at or now
    if state.level == "nudge":
        if now - nudged_at >= timedelta(hours=settings.welfare_alert_after_hours):
            return Evaluation(WelfareState("alert", nudged_at, now), ("alert",))
        return Evaluation(WelfareState("nudge", nudged_at), ())
    return Evaluation(state, ())
