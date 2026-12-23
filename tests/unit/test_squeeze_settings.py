from pathlib import Path

import pytest
import yaml

from homeserver.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def test_ledger_is_idle_by_default_and_cap_defaults_to_10() -> None:
    s = _settings()
    assert s.squeeze_dir is None
    assert s.build_cache_cap_gb == 10


def test_blank_squeeze_dir_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_SQUEEZE_DIR", "")
    assert _settings().squeeze_dir is None


def test_compose_mounts_the_ledger_read_only_and_off_by_default() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    app = compose["services"]["app"]
    mounts = [v for v in app["volumes"] if v.endswith(":/squeeze:ro")]
    assert mounts == ["${HOMESERVER_SQUEEZE_DIR:-/dev/null}:/squeeze:ro"]
    assert app["environment"]["HOMESERVER_SQUEEZE_DIR"] == "${HOMESERVER_SQUEEZE_DIR:+/squeeze}"
    assert app["environment"]["HOMESERVER_BUILD_CACHE_CAP_GB"] == "${BUILD_CACHE_CAP_GB:-10}"
