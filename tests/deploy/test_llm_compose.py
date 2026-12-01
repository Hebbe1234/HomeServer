"""`docker compose config` assertions for the optional LLM overlay (compose.llm.yaml)."""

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
        cmd += ["-f", "compose.llm.yaml"]
    cmd += ["config", "--format", "json"]
    clean = {
        k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "OLLAMA_", "COMPOSE_"))
    }
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=clean)  # noqa: S603
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


def test_default_stack_is_unchanged(tmp_path: Path) -> None:
    assert set(_services(tmp_path, overlay=False)) == {"db", "app"}


def test_overlay_adds_ollama_with_memory_limit(tmp_path: Path) -> None:
    services = _services(tmp_path, overlay=True)
    assert {"db", "app", "ollama"} <= set(services)
    assert int(services["ollama"]["mem_limit"]) == 3 * 1024**3


def test_ollama_port_is_loopback_only(tmp_path: Path) -> None:
    (port,) = _services(tmp_path, overlay=True)["ollama"]["ports"]
    assert port["host_ip"] == "127.0.0.1"
    assert port["target"] == 11434
