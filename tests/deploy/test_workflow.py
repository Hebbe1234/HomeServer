"""Assertions on .github/workflows/deploy.yml (requires PyYAML)."""

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "deploy.yml"


@pytest.fixture(scope="module")
def wf() -> dict:
    data = yaml.safe_load(WORKFLOW.read_text())
    # PyYAML parses the key `on` as boolean True.
    if True in data:
        data["on"] = data.pop(True)
    return data


@pytest.fixture(scope="module")
def job(wf: dict) -> dict:
    assert list(wf["jobs"]) == ["deploy"]
    return wf["jobs"]["deploy"]


def test_name(wf: dict) -> None:
    assert wf["name"] == "Deploy"


def test_manual_trigger_only(wf: dict) -> None:
    # Nothing deploys automatically: only a person starting it by hand, naming the commit.
    assert list(wf["on"]) == ["workflow_dispatch"]
    assert wf["on"]["workflow_dispatch"] == {
        "inputs": {"sha": {"description": "Commit on master to deploy", "required": True}}
    }


def test_runs_on(job: dict) -> None:
    assert job["runs-on"] == ["self-hosted", "homeserver"]


def test_concurrency(wf: dict) -> None:
    assert wf["concurrency"] == {"group": "deploy", "cancel-in-progress": False}


def test_permissions(wf: dict) -> None:
    assert wf["permissions"] == {"contents": "read"}


def test_timeout(job: dict) -> None:
    assert isinstance(job["timeout-minutes"], int)


def test_script_step_uses_env_sha(job: dict) -> None:
    steps = job["steps"]
    assert len(steps) == 1
    step = steps[0]
    assert "uses" not in step
    assert step["env"] == {"SHA": "${{ inputs.sha }}"}
    assert 'bash /opt/homeserver/deploy/deploy.sh "$SHA"' in step["run"]
    assert "${{" not in step["run"]


def test_compose_services_cap_container_logs() -> None:
    compose = yaml.safe_load((WORKFLOW.parents[2] / "compose.yaml").read_text())
    for name in ("db", "app"):
        logging = compose["services"][name]["logging"]
        assert logging["driver"] == "json-file", name
        assert logging["options"] == {"max-size": "10m", "max-file": "3"}, name
