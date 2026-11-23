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
