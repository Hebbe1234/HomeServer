from datetime import UTC, datetime
from pathlib import Path

from homeserver.sources.agent_runs.parser import AgentRun, parse_log_name, parse_run

FIXTURES = Path(__file__).parent.parent / "fixtures" / "agent_runs"


def _run(name: str) -> AgentRun | None:
    with (FIXTURES / name).open() as fh:
        return parse_run(name, fh)


def test_all_five_agents_parse() -> None:
    expected = {
        "run-20261208-100001.log": "autopilot",
        "breakdown-20261208-100001.log": "breakdown",
        "janitor-20261208-100001.log": "janitor",
        "merger-20261208-100001.log": "merger",
        "ideas-20261208-100001.log": "ideas",
    }
    for name, agent in expected.items():
        assert _run(name) == AgentRun(
            agent,
            datetime(2026, 12, 8, 10, 0, 1, tzinfo=UTC),
            datetime(2026, 12, 8, 10, 20, 44, tzinfo=UTC),
            0,
        )


def test_timeout_exit_code_with_trailing_output() -> None:
    run = _run("janitor-20261208-120001.log")
    assert run is not None and run.exit_code == 124
    assert run.end == datetime(2026, 12, 8, 12, 40, 1, tzinfo=UTC)


def test_unfinished_run_has_no_end() -> None:
    run = _run("run-20261208-140001.log.tmp")
    assert run == AgentRun("autopilot", datetime(2026, 12, 8, 14, 0, 1, tzinfo=UTC))


def test_missing_markers_fall_back_to_the_file_name_stamp() -> None:
    run = _run("ideas-20261208-160001.log")
    assert run == AgentRun("ideas", datetime(2026, 12, 8, 16, 0, 1, tzinfo=UTC))


def test_foreign_names_are_not_agent_logs() -> None:
    for name in ("notes.txt", "other-20261208-100001.log", "run-2026-1.log", ".janitor-lock"):
        assert parse_log_name(name) is None
    assert parse_run("notes.txt", ["== 2026-12-08T10:00:01+00:00 start"]) is None


def test_offset_start_is_normalised_to_utc() -> None:
    run = parse_run("merger-20261208-110001.log", ["== 2026-12-08T11:00:01+01:00 start"])
    assert run is not None and run.start == datetime(2026, 12, 8, 10, 0, 1, tzinfo=UTC)


def test_skip_lines_reduce_the_reason_to_a_class() -> None:
    from homeserver.sources.agent_runs.parser import AgentSkip, parse_skip_line

    cases = {
        "2026-12-08T10:00:01Z skip autopilot red memory pressure 31.5%": "memory",
        "2026-12-08T10:00:01Z skip autopilot red swap 95% with 200 MB available": "swap",
        "2026-12-08T10:00:01Z skip autopilot amber swap 75%": "swap",
        "2026-12-08T10:00:01Z skip autopilot red deploy in progress": "deploy",
        "2026-12-08T10:00:01Z skip autopilot amber 3 claude processes running": "running",
        "2026-12-08T10:00:01Z skip autopilot red 5-hour token budget used 120%": "budget",
        "2026-12-08T10:00:01Z skip autopilot red deploy in progress,swap 80%": "deploy",
    }
    for line, cls in cases.items():
        got = parse_skip_line(line)
        assert got is not None and got.reason_class == cls, line
    first = parse_skip_line(next(iter(cases)))
    assert first == AgentSkip(
        "autopilot", datetime(2026, 12, 8, 10, 0, 1, tzinfo=UTC), "red", "memory"
    )


def test_malformed_skip_lines_are_ignored() -> None:
    from homeserver.sources.agent_runs.parser import parse_skip_line

    for line in [
        "",
        "garbage",
        "yesterday skip autopilot red swap 99%",
        "2026-12-08T10:00:01Z skip autopilot purple swap 99%",
        "2026-12-08T10:00:01Z skip autopilot red something unknown",
        "2026-12-08T10:00:01Z run autopilot red swap 99%",
        "2026-12-08T10:00:01 skip autopilot red swap 99%",  # no zone
        "2026-12-08T10:00:01Z skip Bad_Agent! red swap 99%",
    ]:
        assert parse_skip_line(line) is None, line
