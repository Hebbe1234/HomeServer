import json
from datetime import UTC, datetime, timedelta

from homeserver.engine import (
    AgentRunIn,
    AgentSkipIn,
    LampIn,
    McpCallIn,
    ShipIn,
    SourceRunIn,
    engine_events,
    lamp_state,
    next_run,
    vitals,
)

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


def _t(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


def _all(
    n: int = 1,
) -> tuple[list[SourceRunIn], list[McpCallIn], list[AgentRunIn], list[AgentSkipIn], list[ShipIn]]:
    return (
        [SourceRunIn(1, _t(1), "weather", True, 14), SourceRunIn(2, _t(5), "ynab", False, 0)],
        [McpCallIn(1, _t(2), "get_today", "claude-laptop", 3, 800, True)],
        [AgentRunIn("autopilot|x", _t(3), "autopilot", _t(13), 0)],
        [AgentSkipIn("janitor|y", _t(4), "janitor", "budget")],
        [ShipIn("merged_pr", 77, _t(6))],
    )


def test_newest_first_across_all_kinds() -> None:
    events = engine_events(*_all())
    assert [e["kind"] for e in events] == [
        "ship",
        "source_run",
        "agent_skip",
        "agent_run",
        "mcp_call",
        "source_run",
    ]
    assert events[1]["ok"] is False


def test_details_are_counts_durations_and_words() -> None:
    by_kind = {e["kind"]: e for e in engine_events(*_all())}
    assert by_kind["mcp_call"]["detail"] == "claude-laptop, 3 rows, 0.8 s"
    assert by_kind["mcp_call"]["label"] == "get_today"
    assert by_kind["agent_run"]["detail"] == "ok, 600.0 s"
    assert by_kind["ship"]["label"] == "PR merged #77"


def test_cursor_pages_without_duplicates() -> None:
    first = engine_events(*_all(), limit=4)
    second = engine_events(*_all(), before=first[-1]["id"], limit=4)
    assert len(first) == 4
    assert len(second) == 2
    ids = [e["id"] for e in first + second]
    assert len(set(ids)) == 6 == len(ids)
    assert ids == sorted(ids, reverse=True)


def test_limit_is_clamped() -> None:
    many = [SourceRunIn(i, _t(i), "s", True, 1) for i in range(250)]
    assert len(engine_events(many, [], [], [], [], limit=1000)) == 200
    assert len(engine_events(many, [], [], [], [])) == 40
    assert len(engine_events(many, [], [], [], [], limit=0)) == 1


def test_empty() -> None:
    assert engine_events([], [], [], [], []) == []


def test_running_agent_and_failed_exit() -> None:
    runs = [
        AgentRunIn("a", _t(1), "autopilot", None, None),
        AgentRunIn("b", _t(2), "merger", _t(3), 2),
    ]
    events = engine_events([], [], runs, [], [])
    assert (events[0]["detail"], events[0]["ok"]) == ("exit 2, 60.0 s", False)
    assert (events[1]["detail"], events[1]["ok"]) == ("running", True)


def test_output_has_only_the_documented_keys() -> None:
    events = engine_events(*_all())
    assert {tuple(sorted(e)) for e in events} == {("at", "detail", "id", "kind", "label", "ok")}
    json.dumps(events, default=str)


def _lamp(**kw: object) -> LampIn:
    base: dict[str, object] = {
        "name": "s",
        "interval_minutes": 30,
        "manual": False,
        "last_success": None,
        "last_attempt": None,
        "last_error": None,
        "stale": True,
    }
    return LampIn(**{**base, **kw})  # type: ignore[arg-type]


def test_lamp_states() -> None:
    assert lamp_state(_lamp()) == "idle"
    assert lamp_state(_lamp(last_success=T0, last_attempt=T0, stale=False)) == "up"
    assert lamp_state(_lamp(last_success=T0, last_attempt=T0, stale=True)) == "stale"
    assert lamp_state(_lamp(last_attempt=T0, last_error="boom", stale=True)) == "failing"
    assert (
        lamp_state(_lamp(last_success=T0, last_attempt=T0, last_error="x", stale=False))
        == "failing"
    )
    assert lamp_state(_lamp(manual=True, stale=False)) == "idle"


def test_next_run_picks_earliest_due_with_a_fake_clock() -> None:
    now = T0
    a = _lamp(name="a", interval_minutes=60, last_attempt=now - timedelta(minutes=10))
    b = _lamp(name="b", interval_minutes=15, last_attempt=now - timedelta(minutes=10))
    assert next_run([a, b], now) == {"source": "b", "at": now + timedelta(minutes=5)}


def test_next_run_overdue_never_run_and_manual() -> None:
    now = T0
    overdue = _lamp(name="o", interval_minutes=5, last_attempt=now - timedelta(hours=1))
    fresh = _lamp(name="f", interval_minutes=5, last_attempt=now)
    assert next_run([fresh, overdue], now) == {"source": "o", "at": now}
    assert next_run([_lamp(name="n")], now) == {"source": "n", "at": now}
    assert next_run([_lamp(manual=True)], now) is None
    assert next_run([], now) is None


def test_vitals() -> None:
    metrics = {
        "disks": [
            {"path": "/", "total_bytes": 100, "used_bytes": 60, "free_bytes": 12_500_000_000}
        ],
        "memory": {"total_bytes": 200, "available_bytes": 50},
        "load": {"load1": 0.42},
    }
    assert vitals(metrics) == {"disk_free_gb": 12.5, "mem_used_pct": 75.0, "load1": 0.42}
    assert vitals(None) is None
    assert vitals({"disks": [], "memory": {"total_bytes": None}, "load": None}) == {
        "disk_free_gb": None,
        "mem_used_pct": None,
        "load1": None,
    }
