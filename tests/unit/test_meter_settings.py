from homeserver.core.config import Settings


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def test_defaults_are_idle() -> None:
    s = _settings()
    assert s.eloverblik_refresh_token is None
    assert s.eloverblik_metering_point is None
    assert s.meter_extra_dkk_per_kwh == 0.0


def test_env_names_and_token_is_never_shown(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("HOMESERVER_ELOVERBLIK_REFRESH_TOKEN", "s3cret")
    monkeypatch.setenv("HOMESERVER_ELOVERBLIK_METERING_POINT", "571313100000000001")
    monkeypatch.setenv("HOMESERVER_METER_EXTRA_DKK_PER_KWH", "0.42")
    s = _settings()
    assert s.eloverblik_refresh_token is not None
    assert s.eloverblik_refresh_token.get_secret_value() == "s3cret"
    assert s.eloverblik_metering_point == "571313100000000001"
    assert s.meter_extra_dkk_per_kwh == 0.42
    assert "s3cret" not in repr(s)
