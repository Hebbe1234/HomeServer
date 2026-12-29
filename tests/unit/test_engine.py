import json
from datetime import UTC, datetime, timedelta

from homeserver.engine import (
    AgentRunIn,
    AgentSkipIn,
    McpCallIn,
    ShipIn,
    SourceRunIn,
    engine_events,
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
