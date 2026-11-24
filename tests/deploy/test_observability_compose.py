"""`docker compose config` assertions for the optional observability stack (Loki + Grafana)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _compose_available() -> bool:
    if shutil.which("docker") is None:
        return False
    probe = subprocess.run(["docker", "compose", "version"], capture_output=True)  # noqa: S607
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(not _compose_available(), reason="docker compose is not available")

BASE_ENV = {
    "POSTGRES_USER": "u",
    "POSTGRES_PASSWORD": "p",
    "POSTGRES_DB": "d",
    "HOMESERVER_HOME_LAT": "1",
    "HOMESERVER_HOME_LON": "2",
}
GRAFANA_ENV = {
    "GRAFANA_ADMIN_USER": "admin",
    "GRAFANA_ADMIN_PASSWORD": "throwaway",
    "GRAFANA_DB_PASSWORD": "ro-throwaway",
}


def _config(tmp_path: Path, env: dict[str, str], profile: bool) -> subprocess.CompletedProcess[str]:
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
    cmd = ["docker", "compose", "--env-file", str(env_file), "-f", "compose.yaml"]
    if profile:
        cmd += ["-f", "compose.observability.yaml"]
    cmd += ["config", "--format", "json"]
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("GRAFANA_", "COMPOSE_"))}
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=clean)  # noqa: S603


def _services(tmp_path: Path, env: dict[str, str], profile: bool) -> dict:
    result = _config(tmp_path, env, profile)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


def test_services_absent_without_the_stack(tmp_path: Path) -> None:
    services = _services(tmp_path, BASE_ENV, profile=False)
    assert set(services) == {"db", "app"}


def test_services_present_with_the_stack(tmp_path: Path) -> None:
    services = _services(tmp_path, BASE_ENV | GRAFANA_ENV, profile=True)
    assert {"db", "app", "loki", "grafana"} <= set(services)


def test_stack_without_admin_password_fails(tmp_path: Path) -> None:
    result = _config(tmp_path, BASE_ENV | {"GRAFANA_DB_PASSWORD": "ro-throwaway"}, profile=True)
    assert result.returncode != 0
    assert "GRAFANA_ADMIN_PASSWORD" in result.stderr


def test_stack_without_db_password_fails(tmp_path: Path) -> None:
    env = BASE_ENV | {"GRAFANA_ADMIN_PASSWORD": "throwaway"}
    result = _config(tmp_path, env, profile=True)
    assert result.returncode != 0
    assert "GRAFANA_DB_PASSWORD" in result.stderr


def test_grafana_gets_the_read_only_db_credentials(tmp_path: Path) -> None:
    env = _services(tmp_path, BASE_ENV | GRAFANA_ENV, profile=True)["grafana"]["environment"]
    assert env["GRAFANA_DB_PASSWORD"] == "ro-throwaway"  # noqa: S105
    assert env["POSTGRES_DB"] == "d"
    # the application's own database password is never handed to Grafana
    assert "POSTGRES_PASSWORD" not in env and "POSTGRES_USER" not in env


def test_grafana_has_no_anonymous_access_or_signup(tmp_path: Path) -> None:
    grafana = _services(tmp_path, BASE_ENV | GRAFANA_ENV, profile=True)["grafana"]
    env = grafana["environment"]
    assert env["GF_AUTH_ANONYMOUS_ENABLED"] == "false"
    assert env["GF_USERS_ALLOW_SIGN_UP"] == "false"
    assert env["GF_SECURITY_ADMIN_PASSWORD"] == "throwaway"  # noqa: S105


def test_grafana_published_on_the_configured_host_only(tmp_path: Path) -> None:
    grafana = _services(tmp_path, BASE_ENV | GRAFANA_ENV, profile=True)["grafana"]
    (port,) = grafana["ports"]
    assert port["host_ip"] == "127.0.0.1"
    assert (port["target"], port["published"]) == (3000, "3000")


def test_loki_is_not_published(tmp_path: Path) -> None:
    loki = _services(tmp_path, BASE_ENV | GRAFANA_ENV, profile=True)["loki"]
    assert not loki.get("ports")


@pytest.mark.parametrize("name", ["loki", "grafana"])
def test_services_are_bounded_and_logged_like_the_others(tmp_path: Path, name: str) -> None:
    svc = _services(tmp_path, BASE_ENV | GRAFANA_ENV, profile=True)[name]
    assert svc["mem_limit"]
    assert svc["logging"]["driver"] == "json-file"
    assert svc["restart"] == "unless-stopped"
    assert ":" in svc["image"].rsplit("/", 1)[-1]  # pinned tag


def test_default_services_are_unchanged_by_the_stack(tmp_path: Path) -> None:
    plain = _services(tmp_path, BASE_ENV, profile=False)
    with_stack = _services(tmp_path, BASE_ENV | GRAFANA_ENV, profile=True)
    assert plain["app"] == with_stack["app"]
    assert plain["db"] == with_stack["db"]


def test_loki_retention_is_14_days() -> None:
    text = (ROOT / "grafana" / "loki.yaml").read_text()
    assert "retention_period: 336h" in text
    assert "retention_enabled: true" in text


def test_promtail_mounts_only_the_log_directory_read_only(tmp_path: Path) -> None:
    env = BASE_ENV | GRAFANA_ENV | {"AGENT_LOG_DIR": "/srv/agent-logs"}
    promtail = _services(tmp_path, env, profile=True)["promtail"]
    mounts = {v["target"]: v for v in promtail["volumes"]}
    logs = mounts["/var/log/agents"]
    assert (logs["source"], logs["read_only"]) == ("/srv/agent-logs", True)
    assert not promtail.get("ports")
    # Everything else is the read-only config file and the positions volume.
    assert set(mounts) == {"/var/log/agents", "/etc/promtail/promtail.yaml", "/positions"}
    assert mounts["/etc/promtail/promtail.yaml"]["read_only"] is True
    assert "/var/run/docker.sock" not in str(promtail["volumes"])


def test_log_directory_defaults_to_the_cron_log_location(tmp_path: Path) -> None:
    promtail = _services(tmp_path, BASE_ENV | GRAFANA_ENV, profile=True)["promtail"]
    sources = {v["source"] for v in promtail["volumes"]}
    assert "/var/log/homeserver-agents" in sources
