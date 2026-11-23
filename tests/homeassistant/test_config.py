import re
from collections.abc import Callable
from typing import Any

import pytest

from homeserver.api.weather import CurrentWeather
from tests.homeassistant.conftest import RAW

ENTITIES = {
    "sensor.homeserver_weather_temperature",
    "sensor.homeserver_weather_wind",
    "sensor.homeserver_weather_condition",
    "sensor.homeserver_weather_as_of",
    "binary_sensor.homeserver_weather_stale",
}


def _rest(package: dict[str, Any]) -> dict[str, Any]:
    return package["sensor"][0]


def test_resource_points_at_app_service(package: dict[str, Any]) -> None:
    rest = _rest(package)
    assert rest["platform"] == "rest"
    assert rest["resource"] == "http://app:8000/weather/current"
    assert rest["scan_interval"] == 300
    assert rest["timeout"] == 10


def test_every_json_field_used_exists_in_api_model(package: dict[str, Any]) -> None:
    rest = _rest(package)
    used = set(re.findall(r"value_json\.(\w+)", rest["value_template"]))
    used |= set(rest["json_attributes"])
    assert used
    assert used <= set(CurrentWeather.model_fields)


@pytest.mark.parametrize(
    ("code", "text"),
    [(0, "Clear"), (3, "Cloudy"), (45, "Fog"), (61, "Rain"), (71, "Snow"), (95, "Thunderstorm")],
)
def test_condition_template_maps_known_codes(
    template_sensors: dict[str, dict[str, Any]], render: Callable[..., str], code: int, text: str
) -> None:
    state = template_sensors["homeserver_weather_condition"]["state"]
    assert render(state, raw_state="x", attrs={"weather_code": code}) == text


def test_condition_template_unknown_code_is_unknown(
    template_sensors: dict[str, dict[str, Any]], render: Callable[..., str]
) -> None:
    state = template_sensors["homeserver_weather_condition"]["state"]
    assert render(state, raw_state="x", attrs={"weather_code": 999}) == "Unknown"


def test_template_entities_match_expected_ids(
    template_sensors: dict[str, dict[str, Any]],
) -> None:
    ids = {f"{e['kind']}.{e['unique_id']}" for e in template_sensors.values()}
    assert ids == ENTITIES


@pytest.mark.parametrize("raw_state", ["unavailable", "unknown"])
def test_sensors_unavailable_when_app_has_no_data(
    template_sensors: dict[str, dict[str, Any]], render: Callable[..., str], raw_state: str
) -> None:
    for entity in template_sensors.values():
        assert RAW in entity["availability"]
        assert render(entity["availability"], raw_state=raw_state).lower() == "false"


def test_sensors_available_when_app_has_data(
    template_sensors: dict[str, dict[str, Any]], render: Callable[..., str]
) -> None:
    for entity in template_sensors.values():
        assert render(entity["availability"], raw_state="2026-11-23T10:00:00+00:00") == "True"


def test_value_templates_use_api_attributes(
    template_sensors: dict[str, dict[str, Any]], render: Callable[..., str]
) -> None:
    attrs = {
        "temperature_c": 7.5,
        "wind_kmh": 12.0,
        "weather_code": 3,
        "as_of": "2026-11-23T10:00:00+00:00",
        "stale": True,
    }
    out = {
        uid: render(e["state"], raw_state="x", attrs=attrs) for uid, e in template_sensors.items()
    }
    assert out["homeserver_weather_temperature"] == "7.5"
    assert out["homeserver_weather_wind"] == "12.0"
    assert out["homeserver_weather_as_of"] == "2026-11-23T10:00:00+00:00"
    assert out["homeserver_weather_stale"].lower() == "true"


def test_units_and_device_classes(template_sensors: dict[str, dict[str, Any]]) -> None:
    assert template_sensors["homeserver_weather_temperature"]["unit_of_measurement"] == "°C"
    assert template_sensors["homeserver_weather_wind"]["unit_of_measurement"] == "km/h"
    assert template_sensors["homeserver_weather_as_of"]["device_class"] == "timestamp"


def _walk(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        found.append(node)
        for v in node.values():
            found.extend(_walk(v))
    elif isinstance(node, list):
        for v in node:
            found.extend(_walk(v))
    return found


def test_dashboard_has_stale_banner(dashboard: dict[str, Any]) -> None:
    banners = [
        n
        for n in _walk(dashboard)
        if n.get("type") == "conditional"
        and any(
            c.get("entity") == "binary_sensor.homeserver_weather_stale" and c.get("state") == "on"
            for c in n.get("conditions", [])
        )
    ]
    assert banners
    assert "sensor.homeserver_weather_as_of" in str(banners[0]["card"])
    assert "old data" in str(banners[0]["card"])


def test_dashboard_entities_are_defined_by_the_package(dashboard: dict[str, Any]) -> None:
    referenced = {n["entity"] for n in _walk(dashboard) if isinstance(n.get("entity"), str)} | set(
        re.findall(r"(?:sensor|binary_sensor)\.\w+", str(dashboard))
    )
    assert referenced
    assert referenced <= ENTITIES
    assert {
        "sensor.homeserver_weather_temperature",
        "sensor.homeserver_weather_condition",
        "sensor.homeserver_weather_wind",
    } <= referenced


def test_configuration_registers_yaml_dashboard(configuration: dict[str, Any]) -> None:
    assert configuration["homeassistant"]["packages"] == "!include_dir_named packages"
    assert "default_config" in configuration
    dashboards = configuration["lovelace"]["dashboards"]
    entry = dashboards["dashboard-homeserver"]
    assert entry["mode"] == "yaml"
    assert entry["filename"] == "dashboards/home.yaml"
