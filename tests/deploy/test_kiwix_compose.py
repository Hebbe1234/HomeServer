"""`docker compose config` assertions for the optional Ark overlay (compose.kiwix.yaml)."""

import json
import os
import subprocess
from pathlib import Path

import pytest
from tests.deploy.test_media_compose import BASE_ENV, ROOT, _compose_available

pytestmark = pytest.mark.skipif(not _compose_available(), reason="docker compose is not available")


def _services(tmp_path: Path, overlay: bool) -> dict:
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in BASE_ENV.items()))
    cmd = ["docker", "compose", "--env-file", str(env_file), "-f", "compose.yaml"]
    if overlay:
        cmd += ["-f", "compose.kiwix.yaml"]
    cmd += ["config", "--format", "json"]
    clean = {
        k: v for k, v in os.environ.items() if not k.startswith(("ARK_", "KIWIX_", "COMPOSE_"))
    }
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=clean)  # noqa: S603
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


def test_default_stack_is_unchanged(tmp_path: Path) -> None:
    assert set(_services(tmp_path, overlay=False)) == {"db", "app"}


def test_overlay_adds_kiwix_with_limits_and_restart(tmp_path: Path) -> None:
    kiwix = _services(tmp_path, overlay=True)["kiwix"]
    assert int(kiwix["mem_limit"]) == 1024**3
    assert kiwix["restart"] == "unless-stopped"
    assert kiwix["logging"]["options"]["max-file"] == "3"
    assert ":latest" not in kiwix["image"]


def test_app_gets_the_ark_url(tmp_path: Path) -> None:
    env = _services(tmp_path, overlay=True)["app"]["environment"]
    assert env["HOMESERVER_ARK_URL"] == ""
    assert env["HOMESERVER_ARK_INTERVAL_MINUTES"] == "1440"


def test_kiwix_serves_the_default_danish_zims(tmp_path: Path) -> None:
    command = _services(tmp_path, overlay=True)["kiwix"]["command"]
    assert any(c.startswith("wikipedia_da_all_maxi") for c in command)
    assert any(c.startswith("wiktionary_da_all_nopic") for c in command)


def test_zim_volume_is_read_only(tmp_path: Path) -> None:
    (volume,) = _services(tmp_path, overlay=True)["kiwix"]["volumes"]
    assert volume["target"] == "/data"
    assert volume["read_only"] is True


def test_kiwix_port_is_loopback_only(tmp_path: Path) -> None:
    (port,) = _services(tmp_path, overlay=True)["kiwix"]["ports"]
    assert port["host_ip"] == "127.0.0.1"
    assert port["target"] == 8080
