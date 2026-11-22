import pytest
from pydantic import ValidationError

from homeserver.core.config import Settings


def test_settings_read_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "55.68")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "12.57")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.home_lat == 55.68
    assert settings.weather_interval_minutes == 15
    assert settings.port == 8000


def test_settings_require_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HOMESERVER_DATABASE_URL", raising=False)
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "1")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]
