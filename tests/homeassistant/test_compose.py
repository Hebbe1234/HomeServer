import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def compose() -> dict[str, Any]:
    data = yaml.safe_load((ROOT / "compose.yaml").read_text())
    assert isinstance(data, dict)
    return data


@pytest.fixture(scope="module")
def ha(compose: dict[str, Any]) -> dict[str, Any]:
    service = compose["services"]["homeassistant"]
    assert isinstance(service, dict)
    return service


def test_pinned_image_tag(ha: dict[str, Any]) -> None:
    m = re.fullmatch(
        r"ghcr\.io/home-assistant/home-assistant:\$\{HA_IMAGE_TAG:-(\d{4}\.\d+\.\d+)\}", ha["image"]
    )
    assert m, ha["image"]


def test_config_files_mounted_read_only_over_volume(
    ha: dict[str, Any], compose: dict[str, Any]
) -> None:
    volumes = ha["volumes"]
    assert "ha_config:/config" in volumes
    assert "ha_config" in compose["volumes"]
    for name in ("configuration.yaml", "packages", "dashboards"):
        assert f"./homeassistant/{name}:/config/{name}:ro" in volumes


def test_port_defaults_to_loopback(ha: dict[str, Any]) -> None:
    assert ha["ports"] == ["${HA_HOST:-127.0.0.1}:${HA_PORT:-8123}:8123"]


def test_ha_waits_for_app_healthy(ha: dict[str, Any]) -> None:
    assert ha["depends_on"]["app"]["condition"] == "service_healthy"


def test_healthcheck_and_log_rotation(ha: dict[str, Any], compose: dict[str, Any]) -> None:
    hc = ha["healthcheck"]
    assert "http://127.0.0.1:8123/manifest.json" in " ".join(hc["test"])
    assert int(str(hc["start_period"]).rstrip("s")) >= 120
    assert ha["logging"] == compose["services"]["app"]["logging"]
    assert ha["restart"] == "unless-stopped"


def test_env_example_documents_ha_vars() -> None:
    text = (ROOT / ".env.example").read_text()
    for var in ("HA_HOST", "HA_PORT", "HA_IMAGE_TAG", "TZ"):
        assert re.search(rf"^#?\s*{var}=", text, re.M), var


def test_app_host_is_allowed(compose: dict[str, Any]) -> None:
    allowed = compose["services"]["app"]["environment"]["HOMESERVER_ALLOWED_HOSTS"]
    assert "app" in allowed.split(",")


def test_ci_checks_ha_config() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "check_config" in ci
    assert "HA_IMAGE_TAG" in ci or "home-assistant:" in ci
