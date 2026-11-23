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


def test_settings_require_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HOMESERVER_DATABASE_URL", raising=False)
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "1")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def _base_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "55.68")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "12.57")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("HOMESERVER_WEATHER_INTERVAL_MINUTES", "0"),
        ("HOMESERVER_WEATHER_INTERVAL_MINUTES", "-5"),
        ("HOMESERVER_WEATHER_MAX_AGE_MINUTES", "0"),
        ("HOMESERVER_HOME_LAT", "90.1"),
        ("HOMESERVER_HOME_LAT", "-91"),
        ("HOMESERVER_HOME_LON", "180.5"),
        ("HOMESERVER_HOME_LON", "-181"),
    ],
)
def test_settings_reject_out_of_range(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _base_env(monkeypatch)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_settings_have_no_unused_host_port() -> None:
    assert "host" not in Settings.model_fields
    assert "port" not in Settings.model_fields
