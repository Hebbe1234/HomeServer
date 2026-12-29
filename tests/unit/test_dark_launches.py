from typing import Any

import pytest
from pydantic import SecretStr

from homeserver.core.config import Settings
from homeserver.dark_launches import ENTRIES, Entry, evaluate
from homeserver.main import default_registry

BASE: dict[str, Any] = {
    "database_url": "postgresql://u@h/db",
    "home_lat": 55.68,
    "home_lon": 12.57,
}

# Values for every setting a registry entry can require.
ALL_SET: dict[str, Any] = {
    "inflation_category_map": "Groceries=food",
    "nature_enabled": True,
    "todoist_token": SecretStr("t"),
    "tomtom_api_key": SecretStr("k"),
    "commute_home": "55.1,12.1",
    "commute_work": "55.2,12.2",
    "letterboxd_user": "me",
    "jellyfin_url": "http://j",
    "jellyfin_api_key": SecretStr("k"),
    "sonarr_url": "http://s",
    "sonarr_api_key": SecretStr("k"),
    "tmdb_api_key": SecretStr("k"),
    "edition_enabled": True,
    "news_feeds": '[{"name": "A", "url": "http://example.org/feed", "marker": "category:B"}]',
    "github_token": SecretStr("k"),
    "garmin_email": "a@b.c",
    "garmin_password": SecretStr("p"),
    "agent_log_dir": "/data/agents",
    "claude_usage_dir": "/data/usage",
    "instapaper_access_token": SecretStr("k"),
    "ynab_access_token": SecretStr("k"),
    "ynab_budget_id": "b",
    "whats_on_enabled": True,
    "router_url": "http://192.168.1.1/",
    "router_user": "u",
    "router_password": SecretStr("p"),
    "line_enabled": True,
    "line_router_host": "192.168.1.1",
    "library_card": SecretStr("c"),
    "library_pin": SecretStr("p"),
    "eloverblik_refresh_token": SecretStr("k"),
    "eloverblik_metering_point": "571",
    "storygraph_cookie": SecretStr("c"),
    "storygraph_username": "me",
    "simkl_client_id": "cid",
    "simkl_refresh_token": SecretStr("rt"),
    "parcels_api_key": SecretStr("pk"),
    "google_client_id": "id",
    "google_client_secret": SecretStr("s"),
}

# Defaults that switch an optional entry on; the "nothing set" settings turn them off.
NONE_SET: dict[str, Any] = {
    "nature_enabled": False,
    "whats_on_enabled": False,
    "garmin_token_file": "/nonexistent/garmin-token",
}


def _settings(**extra: Any) -> Settings:
    return Settings(_env_file=None, **BASE, **extra)  # type: ignore[call-arg]


def test_nothing_set_every_entry_is_dark_with_its_missing_names() -> None:
    statuses = {s.name: s for s in evaluate(_settings(**NONE_SET))}
    assert set(statuses) == {e.name for e in ENTRIES}
    assert all(not s.registered and s.is_dark for s in statuses.values())
    assert statuses["todoist"].missing == ("todoist_token",)
    assert statuses["commute"].missing == ("tomtom_api_key", "commute_home", "commute_work")
    assert statuses["jellyfin"].missing == ("jellyfin_url", "jellyfin_api_key")


def test_all_set_none_dark() -> None:
    statuses = evaluate(_settings(**ALL_SET))
    assert [s.name for s in statuses if not s.registered] == []
    assert all(s.missing == () for s in statuses)


def test_partly_set_names_only_the_missing_ones_and_never_values() -> None:
    s = {x.name: x for x in evaluate(_settings(tomtom_api_key=SecretStr("secret-key")))}
    assert s["commute"].missing == ("commute_home", "commute_work")
    assert "secret-key" not in repr(s["commute"])


def test_parked_entry_is_reported_but_not_counted_dark() -> None:
    statuses = {s.name: s for s in evaluate(_settings(**NONE_SET), ["todoist"])}
    assert statuses["todoist"].parked is True and statuses["todoist"].is_dark is False
    assert statuses["github"].parked is False and statuses["github"].is_dark is True


def test_parked_setting_is_parsed_from_comma_list() -> None:
    assert _settings(dark_launch_parked=" todoist, fjord ,").dark_launch_parked_list == [
        "todoist",
        "fjord",
    ]


def test_fallbacks_register_without_the_plain_requirements() -> None:
    by = lambda **kw: {s.name: s for s in evaluate(_settings(**NONE_SET | kw))}  # noqa: E731
    assert by(radarr_url="http://r", radarr_api_key=SecretStr("k"))["arr"].registered
    assert by(line_enabled=True, router_url="http://r/")["line"].registered
    assert not by(line_enabled=True)["line"].registered


# Guard: the registry and main.py agree.


def test_every_required_name_is_a_setting() -> None:
    for entry in ENTRIES:
        for name in entry.required:
            assert name in Settings.model_fields, (entry.name, name)
    assert set(ALL_SET) <= set(Settings.model_fields)


def test_entry_names_are_unique() -> None:
    names = [e.name for e in ENTRIES]
    assert len(names) == len(set(names))


def _gating(entries: tuple[Entry, ...] = ENTRIES) -> set[str]:
    return {e.name for e in entries if e.gates_registration}


@pytest.mark.parametrize("everything", [False, True])
def test_registry_agrees_with_main(everything: bool) -> None:
    settings = _settings(**(ALL_SET if everything else NONE_SET))
    registered = {s.name for s in default_registry(settings).all()}
    for status in evaluate(settings):
        if status.name in _gating():
            assert (status.name in registered) == status.registered, status.name
