from pathlib import Path

import pytest
import yaml

from homeserver.core.config import Settings
from homeserver.main import default_registry

ROOT = Path(__file__).resolve().parents[2]


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def _names(settings: Settings) -> list[str]:
    return [s.name for s in default_registry(settings).all()]


def test_disabled_without_directory() -> None:
    assert "claude_usage" not in _names(_settings())
    assert "claude_usage" not in _names(_settings(claude_usage_dir="  "))


def test_enabled_with_directory_and_defaults() -> None:
    s = _settings(claude_usage_dir="/claude-projects")
    assert s.claude_usage_interval_minutes == 10
    sources = {x.name: x for x in default_registry(s).all()}
    assert sources["claude_usage"].interval_minutes == 10


def test_compose_mounts_transcripts_read_only_and_off_by_default() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    app = compose["services"]["app"]
    mounts = [v for v in app["volumes"] if v.endswith(":/claude-projects:ro")]
    assert mounts == ["${HOMESERVER_CLAUDE_USAGE_DIR:-/dev/null}:/claude-projects:ro"]
    assert app["environment"]["HOMESERVER_CLAUDE_USAGE_DIR"] == (
        "${HOMESERVER_CLAUDE_USAGE_DIR:+/claude-projects}"
    )


def test_blank_env_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_CLAUDE_USAGE_DIR", "")
    assert _settings().claude_usage_dir is None


def test_price_overrides_come_from_json_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "HOMESERVER_CLAUDE_USAGE_PRICES",
        '{"opus": {"input": 1, "output": 2, "cache_read": 3, "cache_write": 4}}',
    )
    assert _settings().claude_usage_prices["opus"].cache_write == 4
    assert _settings().claude_usage_prices["opus"].input == 1
