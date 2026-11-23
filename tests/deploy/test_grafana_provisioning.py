"""Contract tests for the provisioned Grafana datasource and the agent-runs dashboard."""

import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PROV = ROOT / "grafana" / "provisioning"
DASHBOARD = ROOT / "grafana" / "dashboards" / "agent-runs.json"
LOKI_UID = "loki-agent-logs"


def _yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def _panels() -> list[dict]:
    return json.loads(DASHBOARD.read_text())["panels"]


def test_datasource_is_loki_with_the_fixed_uid() -> None:
    (ds,) = _yaml(PROV / "datasources" / "loki.yaml")["datasources"]
    assert ds["type"] == "loki"
    assert ds["uid"] == LOKI_UID
    assert ds["url"] == "http://loki:3100"
    assert ds["isDefault"] is True


def test_dashboard_provider_points_at_the_mounted_directory() -> None:
    (provider,) = _yaml(PROV / "dashboards" / "dashboards.yaml")["providers"]
    assert provider["type"] == "file"
    assert provider["options"]["path"] == "/var/lib/grafana/dashboards"


def test_dashboard_is_valid_json_with_a_stable_uid() -> None:
    data = json.loads(DASHBOARD.read_text())
    assert data["uid"] == "agent-runs"
    assert data["title"]


def test_dashboard_has_the_four_expected_panels() -> None:
    titles = {p["title"] for p in _panels()}
    assert titles == {
        "Run timeline per job (exit code)",
        "Latest summary per job",
        "Logs",
        "Runs and last-run age per job",
    }


def test_every_panel_uses_the_provisioned_datasource() -> None:
    for panel in _panels():
        assert panel["datasource"]["uid"] == LOKI_UID
        for target in panel["targets"]:
            assert target["datasource"]["uid"] == LOKI_UID


def test_every_loki_query_selects_on_the_job_label() -> None:
    exprs = [t["expr"] for p in _panels() for t in p["targets"]]
    assert exprs
    for expr in exprs:
        assert re.search(r"\{[^}]*\bjob(=|=~)", expr), expr


def test_dashboard_has_a_job_variable_and_free_text_search() -> None:
    data = json.loads(DASHBOARD.read_text())
    names = {v["name"] for v in data["templating"]["list"]}
    assert {"job", "search"} <= names


def test_grafana_mounts_provisioning_and_dashboards_read_only_and_sets_home() -> None:
    compose = _yaml(ROOT / "compose.observability.yaml")["services"]["grafana"]
    volumes = compose["volumes"]
    assert "./grafana/provisioning:/etc/grafana/provisioning:ro" in volumes
    assert "./grafana/dashboards:/var/lib/grafana/dashboards:ro" in volumes
    home = compose["environment"]["GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH"]
    assert home == "/var/lib/grafana/dashboards/agent-runs.json"


@pytest.mark.parametrize("job", ["implementer", "breakdown"])
def test_known_jobs_are_shipped(job: str) -> None:
    assert f"job: {job}" in (ROOT / "grafana" / "promtail.yaml").read_text()
