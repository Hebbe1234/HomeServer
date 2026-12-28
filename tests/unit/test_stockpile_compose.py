from pathlib import Path

import pytest
import yaml

from homeserver.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("name", "default"),
    [
        ("HOMESERVER_RAINY_STOCKPILE_ENABLED", "false"),
        ("HOMESERVER_RAINY_STOCKPILE_QUALITY_PROFILE_ID", ""),
        ("HOMESERVER_RAINY_STOCKPILE_ROOT_FOLDER", ""),
    ],
)
def test_compose_passes_the_stockpile_setting_to_the_app(name: str, default: str) -> None:
    env = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]["app"]["environment"]
    assert env.get(name) == f"${{{name}:-{default}}}"


def test_blank_stockpile_overrides_mean_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "57.0")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "10.0")
    monkeypatch.setenv("HOMESERVER_RAINY_STOCKPILE_QUALITY_PROFILE_ID", "")
    monkeypatch.setenv("HOMESERVER_RAINY_STOCKPILE_ROOT_FOLDER", "")

    settings = Settings()

    assert settings.rainy_stockpile_quality_profile_id is None
    assert settings.rainy_stockpile_root_folder is None
