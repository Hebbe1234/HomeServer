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


def test_library_secrets_blank_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    monkeypatch.setenv("HOMESERVER_LIBRARY_CARD", "")
    monkeypatch.setenv("HOMESERVER_LIBRARY_PIN", "  ")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.library_card is None
    assert settings.library_pin is None


def test_library_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    monkeypatch.delenv("HOMESERVER_LIBRARY_CARD", raising=False)
    monkeypatch.delenv("HOMESERVER_LIBRARY_PIN", raising=False)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.library_card is None
    assert settings.library_pin is None
    assert settings.library_interval_minutes == 360
    assert settings.library_max_age_minutes == 1440


@pytest.mark.parametrize("name", ["INTERVAL_MINUTES", "MAX_AGE_MINUTES"])
def test_library_minutes_must_be_positive(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    _base_env(monkeypatch)
    monkeypatch.setenv(f"HOMESERVER_LIBRARY_{name}", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_library_secrets_not_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    monkeypatch.setenv("HOMESERVER_LIBRARY_CARD", "0000000000")
    monkeypatch.setenv("HOMESERVER_LIBRARY_PIN", "0000")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.library_card is not None
    assert settings.library_card.get_secret_value() == "0000000000"
    assert "0000000000" not in repr(settings)
    assert "0000'" not in repr(settings)


def test_electricity_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.electricity_area == "DK1"
    assert settings.electricity_interval_minutes == 60
    assert settings.electricity_max_age_minutes == 180


@pytest.mark.parametrize(
    "name",
    ["HOMESERVER_ELECTRICITY_INTERVAL_MINUTES", "HOMESERVER_ELECTRICITY_MAX_AGE_MINUTES"],
)
@pytest.mark.parametrize("value", ["0", "-5"])
def test_electricity_intervals_must_be_positive(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _base_env(monkeypatch)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_default_registry_contains_electricity(monkeypatch: pytest.MonkeyPatch) -> None:
    from homeserver.main import default_registry

    _base_env(monkeypatch)
    monkeypatch.setenv("HOMESERVER_ELECTRICITY_AREA", "DK2")
    registry = default_registry(Settings(_env_file=None))  # type: ignore[call-arg]
    [source] = [s for s in registry.all() if s.name == "electricity"]
    assert (source.interval_minutes, source.max_age_minutes) == (60, 180)


def test_backup_dir_defaults_to_backups_and_blank_means_skip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql+psycopg://x/y")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "55")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "12")
    assert Settings(_env_file=None).backup_dir == "/backups"  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_BACKUP_DIR", "")
    assert Settings(_env_file=None).backup_dir is None  # type: ignore[call-arg]


def test_ynab_settings_defaults_and_blank_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "1")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "1")
    monkeypatch.setenv("HOMESERVER_YNAB_ACCESS_TOKEN", "")
    monkeypatch.setenv("HOMESERVER_YNAB_BUDGET_ID", " ")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.ynab_access_token is None
    assert settings.ynab_budget_id is None
    assert settings.ynab_interval_minutes == 30
    assert settings.ynab_max_age_minutes == 360


def test_router_settings_defaults_and_blank_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "1")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "1")
    monkeypatch.setenv("HOMESERVER_ROUTER_URL", "")
    monkeypatch.setenv("HOMESERVER_ROUTER_PASSWORD", " ")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.router_url is None
    assert settings.router_user is None
    assert settings.router_password is None
    assert settings.router_interval_minutes == 5
    assert settings.router_max_age_minutes == 30


def test_storygraph_defaults_blank_and_interval_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    monkeypatch.setenv("HOMESERVER_STORYGRAPH_COOKIE", "")
    monkeypatch.setenv("HOMESERVER_STORYGRAPH_USERNAME", " ")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.storygraph_cookie is None
    assert settings.storygraph_username is None
    assert settings.storygraph_interval_minutes == 360
    assert settings.storygraph_max_age_minutes == 1440
    monkeypatch.setenv("HOMESERVER_STORYGRAPH_INTERVAL_MINUTES", "721")
    with pytest.raises(ValueError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_llm_settings_default_to_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.llm_enabled is False
    assert settings.llm_base_url == "http://ollama:11434"
    assert settings.llm_model
    assert settings.llm_gist_hour_utc == 4
    assert settings.llm_max_per_night == 50


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "16:30"),
        ("18:05", "18:05"),
        ("7:00", "07:00"),
        (" 20:15 ", "20:15"),
        ("", "16:30"),
        ("25:00", "16:30"),
        ("16:61", "16:30"),
        ("evening", "16:30"),
        ("16", "16:30"),
    ],
)
def test_triage_time_parses_and_falls_back_to_default(
    monkeypatch: pytest.MonkeyPatch, raw: str | None, expected: str
) -> None:
    _base_env(monkeypatch)
    if raw is not None:
        monkeypatch.setenv("HOMESERVER_TRIAGE_TIME", raw)
    assert Settings(_env_file=None).triage_time == expected  # type: ignore[call-arg]


def test_priorities_file_blank_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    monkeypatch.setenv("HOMESERVER_PRIORITIES_FILE", "")
    assert Settings(_env_file=None).priorities_file is None  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_PRIORITIES_FILE", "/data/p.yaml")
    assert Settings(_env_file=None).priorities_file == "/data/p.yaml"  # type: ignore[call-arg]


def test_ark_url_empty_means_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_env(monkeypatch)
    assert Settings(_env_file=None).ark_url is None  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_ARK_URL", "")
    assert Settings(_env_file=None).ark_url is None  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_ARK_URL", "http://kiwix:8080")
    assert Settings(_env_file=None).ark_url == "http://kiwix:8080"  # type: ignore[call-arg]


def test_ynab_discretionary_categories_default_and_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "1")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "1")
    default = Settings(_env_file=None)  # type: ignore[call-arg]
    assert default.ynab_discretionary_categories.startswith("Eating out,Fun")
    monkeypatch.setenv("HOMESERVER_YNAB_DISCRETIONARY_CATEGORIES", "Cinema")
    assert Settings(_env_file=None).ynab_discretionary_categories == "Cinema"  # type: ignore[call-arg]


def test_sealed_evening_is_on_by_default_and_can_be_switched_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _base_env(monkeypatch)
    assert Settings(_env_file=None).sealed_evening_enabled is True  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_SEALED_EVENING_ENABLED", "false")
    assert Settings(_env_file=None).sealed_evening_enabled is False  # type: ignore[call-arg]
