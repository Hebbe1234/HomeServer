"""`docker compose config` assertions for the optional *arr overlay (compose.arr.yaml)."""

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
    "PIA_OPENVPN_USER": "u",
    "PIA_OPENVPN_PASSWORD": "p",
}


def _config(tmp_path: Path, overlay: bool) -> subprocess.CompletedProcess[str]:
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in BASE_ENV.items()))
    cmd = ["docker", "compose", "--env-file", str(env_file), "-f", "compose.yaml"]
    if overlay:
        cmd += ["-f", "compose.arr.yaml"]
    cmd += ["config", "--format", "json"]
    prefixes = ("ARR_", "COMPOSE_")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(prefixes)}
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=clean)  # noqa: S603


def _services(tmp_path: Path, overlay: bool) -> dict:
    result = _config(tmp_path, overlay)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


ARR = ("sonarr", "radarr", "prowlarr")
PORTS = {"sonarr": 8989, "radarr": 7878, "prowlarr": 9696}


def test_default_file_is_unchanged_by_the_overlay_existing(tmp_path: Path) -> None:
    assert set(_services(tmp_path, overlay=False)) == {"db", "app"}


def test_overlay_adds_the_three_arr_services(tmp_path: Path) -> None:
    assert {"db", "app", *ARR} <= set(_services(tmp_path, overlay=True))


def test_images_are_pinned(tmp_path: Path) -> None:
    services = _services(tmp_path, overlay=True)
    for name in ARR:
        tag = services[name]["image"].rsplit(":", 1)[-1]
        assert tag != "latest" and tag[0].isdigit()


def test_memory_limits_total_one_gigabyte(tmp_path: Path) -> None:
    services = _services(tmp_path, overlay=True)
    assert sum(int(services[n]["mem_limit"]) for n in ARR) == 1024 * 1024 * 1024


def test_config_volumes_are_writable(tmp_path: Path) -> None:
    services = _services(tmp_path, overlay=True)
    for name in ARR:
        volumes = {v["target"]: v for v in services[name]["volumes"]}
        assert not volumes["/config"].get("read_only")


def test_ports_are_loopback_only(tmp_path: Path) -> None:
    services = _services(tmp_path, overlay=True)
    for name in ARR:
        (port,) = services[name]["ports"]
        assert port["host_ip"] == "127.0.0.1"
        assert port["target"] == PORTS[name]


def test_logged_and_restarted_like_the_others(tmp_path: Path) -> None:
    services = _services(tmp_path, overlay=True)
    for name in ARR:
        assert services[name]["logging"]["driver"] == "json-file"
        assert services[name]["restart"] == "unless-stopped"


def test_bazarr_shares_the_media_tree_and_stays_on_loopback(tmp_path: Path) -> None:
    bazarr = _services(tmp_path, overlay=True)["bazarr"]
    assert bazarr["image"].rsplit(":", 1)[-1][0].isdigit()
    assert {v["target"] for v in bazarr["volumes"]} == {"/config", "/data"}
    (port,) = bazarr["ports"]
    assert port["host_ip"] == "127.0.0.1" and port["target"] == 6767
