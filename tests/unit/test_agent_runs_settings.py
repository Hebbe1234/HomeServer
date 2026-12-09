from pathlib import Path

import yaml

from homeserver.core.config import Settings
from homeserver.main import default_registry

ROOT = Path(__file__).resolve().parents[2]


def _names(**extra: object) -> list[str]:
    s = Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )
    return [x.name for x in default_registry(s).all()]


def test_registered_only_with_a_log_directory() -> None:
    assert "agent_runs" not in _names()
    assert "agent_runs" in _names(agent_log_dir="/agent-logs")


def test_compose_mounts_agent_logs_read_only() -> None:
    app = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]["app"]
    mounts = [v for v in app["volumes"] if v.endswith(":/agent-logs:ro")]
    assert mounts == ["${HOMESERVER_AGENT_LOG_DIR_HOST:-/var/log/homeserver-agents}:/agent-logs:ro"]
    assert app["environment"]["HOMESERVER_AGENT_LOG_DIR"] == "/agent-logs"
