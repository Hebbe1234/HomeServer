"""Assertions on .github/workflows/ci.yml and .github/dependabot.yml (requires PyYAML)."""

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

GITHUB = Path(__file__).resolve().parents[2] / ".github"


@pytest.fixture(scope="module")
def ci() -> dict:
    return yaml.safe_load((GITHUB / "workflows" / "ci.yml").read_text())


def _runs(job: dict) -> str:
    return "\n".join(s.get("run", "") for s in job["steps"])


def test_ci_runs_only_when_started_by_hand(ci: dict) -> None:
    triggers = ci.get("on", ci.get(True))
    assert list(triggers) == ["workflow_dispatch"]


def test_concurrency_cancels_superseded_runs(ci: dict) -> None:
    conc = ci["concurrency"]
    assert "github.ref" in conc["group"]
    assert conc["cancel-in-progress"] is True


@pytest.mark.parametrize("name", ["lint", "typecheck", "test"])
def test_uv_cache_enabled(ci: dict, name: str) -> None:
    setup = next(s for s in ci["jobs"][name]["steps"] if "setup-uv" in s.get("uses", ""))
    assert setup["with"]["enable-cache"] is True


def test_coverage_report_printed(ci: dict) -> None:
    runs = _runs(ci["jobs"]["test"])
    assert "--cov=homeserver" in runs
    assert "--cov-report=term-missing" in runs
    assert "--cov-fail-under" not in runs


def test_alembic_check_after_upgrade(ci: dict) -> None:
    runs = _runs(ci["jobs"]["test"])
    assert "alembic upgrade head" in runs
    assert "alembic check" in runs
    assert runs.index("alembic upgrade head") < runs.index("alembic check")


def test_dependabot_docker_ecosystem() -> None:
    cfg = yaml.safe_load((GITHUB / "dependabot.yml").read_text())
    docker = [u for u in cfg["updates"] if u["package-ecosystem"] == "docker"]
    assert len(docker) == 1
    assert docker[0]["directory"] == "/"
    assert docker[0]["schedule"]["interval"] == "weekly"


def test_observability_smoke_job_uses_fixture_logs_and_cleans_up(ci: dict) -> None:
    job = ci["jobs"]["observability-smoke"]
    runs = _runs(job)
    assert "compose.observability.yaml" in runs
    assert job["env"]["AGENT_LOG_DIR"].endswith("tests/fixtures/agent-logs")
    assert "tests/deploy/observability_smoke.sh" in runs
    steps = {s.get("name", ""): s for s in job["steps"]}
    assert any(s.get("if") == "failure()" and "logs" in s.get("run", "") for s in steps.values())
    assert any(s.get("if") == "always()" and "down -v" in s.get("run", "") for s in steps.values())


def test_observability_smoke_uses_throwaway_credentials_only(ci: dict) -> None:
    text = yaml.safe_dump(ci["jobs"]["observability-smoke"])
    assert "GRAFANA_ADMIN_PASSWORD" in text
    assert "secrets." not in text


def test_default_smoke_job_does_not_start_the_observability_stack(ci: dict) -> None:
    assert "observability" not in _runs(ci["jobs"]["compose-smoke"])
