"""The compose-smoke Home Assistant check covers exactly the entities the package defines."""

import re
import stat
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "homeassistant" / "smoke.sh"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _entity_ids(template_sensors: dict[str, dict[str, Any]]) -> set[str]:
    return {f"{e['kind']}.{_slug(e['name'])}" for e in template_sensors.values()}


def test_script_exists_and_is_strict() -> None:
    text = SCRIPT.read_text()
    assert text.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in text
    assert SCRIPT.stat().st_mode & stat.S_IXUSR


def test_script_checks_every_weather_entity(template_sensors: dict[str, dict[str, Any]]) -> None:
    ids = _entity_ids(template_sensors)
    assert len(ids) == 5
    text = SCRIPT.read_text()
    listed = set(re.findall(r"\b(?:binary_)?sensor\.homeserver_weather_\w+", text))
    assert listed == ids


def test_script_uses_onboarding_flow_and_log_check() -> None:
    text = SCRIPT.read_text()
    assert "/api/onboarding/users" in text
    assert "/auth/token" in text
    assert "/api/states/" in text
    assert "manifest.json" in text
    assert "lovelace" in text.lower()


@pytest.fixture(scope="module")
def ci() -> dict[str, Any]:
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())


def test_compose_smoke_runs_script_after_mcp_step(ci: dict[str, Any]) -> None:
    steps = ci["jobs"]["compose-smoke"]["steps"]
    names = [s.get("name", "") for s in steps]
    mcp = names.index("MCP initialize returns 200")
    idx = next(i for i, s in enumerate(steps) if "tests/homeassistant/smoke.sh" in s.get("run", ""))
    assert idx > mcp


def test_failure_dump_includes_ha_logs(ci: dict[str, Any]) -> None:
    steps = ci["jobs"]["compose-smoke"]["steps"]
    dump = next(s for s in steps if s.get("if") == "failure()")
    assert "docker compose logs" in dump["run"]  # all services, including homeassistant


def test_shell_job_lints_the_script(ci: dict[str, Any]) -> None:
    runs = "\n".join(s.get("run", "") for s in ci["jobs"]["shell"]["steps"])
    assert "tests/homeassistant/*.sh" in runs
