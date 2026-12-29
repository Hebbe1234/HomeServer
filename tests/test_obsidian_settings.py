from homeserver.core.config import Settings


def settings() -> Settings:
    return Settings(database_url="postgresql+psycopg://x/y", home_lat=55.68, home_lon=12.57)


def test_defaults_leave_the_source_unregistered() -> None:
    s = settings()
    assert s.obsidian_dir is None
    assert s.obsidian_folder_list == [] and s.obsidian_exclude_list == []
    assert s.obsidian_interval_minutes == 30


def test_empty_dir_is_unset_and_lists_are_trimmed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("HOMESERVER_OBSIDIAN_DIR", "")
    assert settings().obsidian_dir is None
    monkeypatch.setenv("HOMESERVER_OBSIDIAN_DIR", "/obsidian")
    monkeypatch.setenv("HOMESERVER_OBSIDIAN_FOLDERS", " Dagbog, Projekter ,,")
    monkeypatch.setenv("HOMESERVER_OBSIDIAN_EXCLUDE", "Skabeloner")
    s = settings()
    assert s.obsidian_dir == "/obsidian"
    assert s.obsidian_folder_list == ["Dagbog", "Projekter"]
    assert s.obsidian_exclude_list == ["Skabeloner"]
