"""`docker compose config` assertions for the optional Jellyfin overlay (compose.media.yaml)."""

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


def _config(tmp_path: Path, overlay: bool) -> subprocess.CompletedProcess[str]:
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in BASE_ENV.items()))
    cmd = ["docker", "compose", "--env-file", str(env_file), "-f", "compose.yaml"]
    if overlay:
        cmd += ["-f", "compose.media.yaml"]
    cmd += ["config", "--format", "json"]
    prefixes = ("JELLYFIN_", "MEDIA_", "COMPOSE_")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(prefixes)}
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=clean)  # noqa: S603


def _services(tmp_path: Path, overlay: bool) -> dict:
    result = _config(tmp_path, overlay)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


def test_default_file_is_unchanged_by_the_overlay_existing(tmp_path: Path) -> None:
    assert set(_services(tmp_path, overlay=False)) == {"db", "app"}


def test_overlay_validates_with_no_extra_env_vars(tmp_path: Path) -> None:
    assert {"db", "app", "jellyfin"} <= set(_services(tmp_path, overlay=True))


def test_jellyfin_has_memory_limit_and_render_device(tmp_path: Path) -> None:
    jf = _services(tmp_path, overlay=True)["jellyfin"]
    assert jf["mem_limit"]
    assert any(d["source"] == "/dev/dri" for d in jf["devices"])


def test_media_and_config_mounts_are_writable(tmp_path: Path) -> None:
    volumes = {v["target"]: v for v in _services(tmp_path, overlay=True)["jellyfin"]["volumes"]}
    # Writable on purpose (#1693): deleting an item in the Jellyfin UI needs it.
    assert not volumes["/media"].get("read_only")
    assert not volumes["/config"].get("read_only")


def test_jellyfin_port_follows_the_lan_bind_pattern(tmp_path: Path) -> None:
    (port,) = _services(tmp_path, overlay=True)["jellyfin"]["ports"]
    assert port["host_ip"] == "127.0.0.1"
    assert port["target"] == 8096


def test_jellyfin_is_logged_and_restarted_like_the_others(tmp_path: Path) -> None:
    jf = _services(tmp_path, overlay=True)["jellyfin"]
    assert jf["logging"]["driver"] == "json-file"
    assert jf["restart"] == "unless-stopped"
