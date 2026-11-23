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


def test_todoist_settings_default_to_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    monkeypatch.delenv("HOMESERVER_TODOIST_TOKEN", raising=False)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.todoist_token is None
    assert settings.todoist_interval_minutes == 15
    assert settings.todoist_max_age_minutes == 45


def test_todoist_token_is_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    monkeypatch.setenv("HOMESERVER_TODOIST_TOKEN", "abc123")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.todoist_token is not None
    assert settings.todoist_token.get_secret_value() == "abc123"
    assert "abc123" not in repr(settings)


def test_timezone_defaults_to_copenhagen_and_must_be_a_known_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _base_env(monkeypatch)
    assert Settings(_env_file=None).timezone == "Europe/Copenhagen"  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_TIMEZONE", "Europe/Aalborg")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_TIMEZONE", "UTC")
    assert Settings(_env_file=None).timezone == "UTC"  # type: ignore[call-arg]


def test_hidden_label_defaults_to_gemt_and_can_be_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    assert Settings(_env_file=None).todoist_hidden_label == "gemt"  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_TODOIST_HIDDEN_LABEL", "")
    assert Settings(_env_file=None).todoist_hidden_label == ""  # type: ignore[call-arg]
