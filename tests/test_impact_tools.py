import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from homeserver import hubctl
from homeserver.impact_tools import (
    agent_run_seconds,
    find_misses,
    map_from_coverage,
    parse_failed,
    stats_line,
)

MAP = {"files": {"src/homeserver/leaf.py": ["tests/test_a.py"]}}
NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


def test_map_from_coverage_reduces_contexts_to_test_files() -> None:
    cov = {
        "files": {
            "src/homeserver/leaf.py": {
                "contexts": {
                    "1": ["tests/test_a.py::test_x|run", ""],
                    "2": ["tests/unit/test_b.py::test_y|run", "tests/test_a.py::test_z|run"],
                }
            },
            "src/homeserver/empty.py": {"contexts": {"1": [""]}},
        }
    }
    assert map_from_coverage(cov) == {
        "files": {
            "src/homeserver/leaf.py": ["tests/test_a.py", "tests/unit/test_b.py"],
            "src/homeserver/empty.py": [],
        }
    }


def test_parse_failed_returns_sorted_unique_test_files() -> None:
    text = (
        "FAILED tests/test_b.py::test_one - assert 1 == 2\n"
        "ERROR tests/test_c.py::test_two\n"
        "FAILED tests/test_a.py::test_x[param] - boom\n"
        "FAILED tests/test_b.py::test_other\n"
        "noise FAILED not at line start\n"
    )
    assert parse_failed(text) == ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]


def test_failing_test_not_selected_is_a_miss_per_commit() -> None:
    commits = [("abc123", ["src/homeserver/leaf.py"])]
    caught, misses = find_misses(["tests/test_a.py", "tests/test_zzz.py"], commits, MAP)
    assert caught == 1
    assert misses == [
        {
            "commit": "abc123",
            "test": "tests/test_zzz.py",
            "reason": "not selected for src/homeserver/leaf.py",
        }
    ]


def test_unknown_diff_means_full_run_so_nothing_is_missed() -> None:
    commits = [("abc123", ["pyproject.toml"])]
    caught, misses = find_misses(["tests/test_zzz.py"], commits, MAP)
    assert (caught, misses) == (1, [])


def test_no_commits_or_no_failures_has_no_misses() -> None:
    assert find_misses([], [("abc", ["src/homeserver/leaf.py"])], MAP) == (0, [])
    assert find_misses(["tests/test_a.py"], [], MAP) == (0, [])


def _log(d: Path, name: str, start: str, end: str) -> None:
    (d / name).write_text(f"== {start} start\nwork\n== {end} exit 0\n")


def test_agent_run_seconds_reads_start_and_exit_lines(tmp_path: Path) -> None:
    _log(tmp_path, "run-1.log", "2026-12-26T10:00:00+00:00", "2026-12-26T10:10:00+00:00")
    _log(tmp_path, "run-2.log", "2026-12-01T10:00:00+00:00", "2026-12-01T11:00:00+00:00")
    (tmp_path / "run-3.log").write_text("no markers\n")
    assert agent_run_seconds(tmp_path, NOW, days=7) == [600.0]


def test_stats_line_reports_hit_rate_misses_and_minutes_saved() -> None:
    runs = [
        {
            "at": (NOW - timedelta(days=1)).isoformat(),
            "full_seconds": 1200,
            "caught": 3,
            "missed": 1,
        },
        {
            "at": (NOW - timedelta(days=30)).isoformat(),
            "full_seconds": 999,
            "caught": 9,
            "missed": 9,
        },
    ]
    line = stats_line(runs, [300.0, 500.0], NOW)
    assert (
        line == "impact map, last 7 days: hit rate 75%, 1 misses, ~13 min saved per autopilot run"
    )


def test_stats_line_without_runs() -> None:
    assert stats_line([], [], NOW) == "impact map: no builds in the last 7 days"


def test_hub_impacted_stats_prints_line(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "impact-runs.jsonl").write_text(
        json.dumps(
            {"at": datetime.now(UTC).isoformat(), "full_seconds": 600, "caught": 1, "missed": 0}
        )
        + "\n"
    )
    env = {"HUB_IMPACT_DIR": str(tmp_path), "HUB_AGENT_LOG_DIR": str(tmp_path / "logs")}
    rc = hubctl.main(["impacted", "--stats"], env=env)
    assert rc == 0
    assert "hit rate 100%, 0 misses" in capsys.readouterr().out
