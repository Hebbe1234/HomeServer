"""The Promtail config maps agent log files to Loki labels; check it against fixture logs."""

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "agent-logs"
CONFIG = yaml.safe_load((ROOT / "grafana" / "promtail.yaml").read_text())
LOG_DIR = "/var/log/agents"
PREFIX = {
    "implementer": "run",
    "breakdown": "breakdown",
    "janitor": "janitor",
    "merger": "merger",
    "ideas": "ideas",
    "homework": "homework",
    "impact": "impact",
    "shipped-plain": "shipped-plain",
}
JOBS = list(PREFIX)


def _scrape(job: str) -> dict:
    return next(c for c in CONFIG["scrape_configs"] if c["job_name"] == job)


def _labels(job: str) -> dict:
    return _scrape(job)["static_configs"][0]["labels"]


def _stage(job: str, kind: str) -> dict:
    return next(s[kind] for s in _scrape(job)["pipeline_stages"] if kind in s)


def test_loki_is_the_only_destination() -> None:
    assert [c["url"] for c in CONFIG["clients"]] == ["http://loki:3100/loki/api/v1/push"]


@pytest.mark.parametrize(("job", "prefix"), list(PREFIX.items()))
def test_job_label_and_glob_per_file_prefix(job: str, prefix: str) -> None:
    labels = _labels(job)
    assert labels["job"] == job
    assert labels["__path__"] == f"{LOG_DIR}/{prefix}-*.log"


def test_globs_cover_each_fixture_exactly_once() -> None:
    import fnmatch

    for path in sorted(FIXTURES.glob("*.log")):
        hits = [
            j
            for j in JOBS
            if fnmatch.fnmatch(str(Path(LOG_DIR) / path.name), _labels(j)["__path__"])
        ]
        expected = next(j for j, prefix in PREFIX.items() if path.name.startswith(prefix + "-"))
        assert hits == [expected], path.name


@pytest.mark.parametrize("job", JOBS)
def test_run_label_comes_from_the_timestamp_in_the_file_name(job: str) -> None:
    regex = _stage(job, "regex")
    assert regex["source"] == "filename"
    pattern = re.compile(regex["expression"])
    path = next(FIXTURES.glob(f"{PREFIX[job]}-*.log"))
    match = pattern.search(f"{LOG_DIR}/{path.name}")
    assert match
    assert match["run"] == re.search(r"\d{8}-\d{6}", path.name)[0]
    assert "run" in _stage(job, "labels")


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("run-20261123-143001.log", "0"),
        ("run-20261123-153001.log", "1"),
        ("run-20261123-163001.log", "124"),
        ("breakdown-20261123-083001.log", "0"),
        ("breakdown-20261123-093001.log", "1"),
        ("breakdown-20261123-103001.log", "124"),
        ("janitor-20261123-083001.log", "0"),
        ("janitor-20261123-093001.log", "1"),
        ("janitor-20261123-103001.log", "124"),
        ("merger-20261123-083001.log", "0"),
        ("merger-20261123-093001.log", "1"),
        ("merger-20261123-103001.log", "124"),
        ("ideas-20261123-083001.log", "0"),
        ("ideas-20261123-093001.log", "1"),
        ("ideas-20261123-103001.log", "124"),
        ("homework-20261123-083001.log", "0"),
        ("homework-20261123-093001.log", "1"),
        ("homework-20261123-103001.log", "124"),
        ("impact-20261123-083001.log", "0"),
        ("impact-20261123-093001.log", "1"),
        ("impact-20261123-103001.log", "124"),
    ],
)
def test_exit_marker_parsed_from_the_last_line(name: str, code: str) -> None:
    job = next(j for j, prefix in PREFIX.items() if name.startswith(prefix + "-"))
    exit_stage = next(
        s["regex"]
        for s in _scrape(job)["pipeline_stages"]
        if "exit_code" in s.get("regex", {}).get("expression", "")
    )
    text = (FIXTURES / name).read_text()
    match = re.search(exit_stage["expression"], text)
    assert match
    assert match["exit_code"] == code


def test_exit_code_is_structured_metadata_not_a_label() -> None:
    stage = _stage("implementer", "structured_metadata")
    assert "exit_code" in stage
    assert "exit_code" not in _stage("implementer", "labels")


def test_multiline_keeps_the_summary_in_one_entry() -> None:
    multi = _stage("implementer", "multiline")
    first = re.compile(multi["firstline"])
    assert first.match("== 2026-11-23T14:30:01+00:00 start")
    assert not first.match("- #146: merged.")


@pytest.mark.parametrize("job", JOBS)
def test_entry_time_is_the_run_start_from_the_log_not_the_collection_time(job: str) -> None:
    # Without a timestamp stage Loki stamps entries with the moment Promtail read the file, so old
    # runs all bunch together at the last restart and "latest run" is arbitrary (issue #320).
    stages = _scrape(job)["pipeline_stages"]
    kinds = [next(iter(s)) for s in stages]
    stage = _stage(job, "timestamp")
    assert stage["format"] == "RFC3339"
    start_regex = next(
        s["regex"]
        for s in stages
        if "regex" in s
        and stage["source"] in s["regex"]["expression"]
        and "start" in s["regex"]["expression"]
    )
    for path in sorted(FIXTURES.glob(f"{PREFIX[job]}-*.log")):
        match = re.search(start_regex["expression"], path.read_text())
        assert match, path.name
        assert match[stage["source"]].startswith("2026-11-23T")
    # the timestamp is read from the joined entry, so it must come after the multiline stage
    assert kinds.index("multiline") < kinds.index("timestamp")
    assert kinds.index("regex", kinds.index("multiline")) < kinds.index("timestamp")
