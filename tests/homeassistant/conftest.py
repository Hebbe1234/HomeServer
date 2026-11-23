"""Loaders for the repo-owned Home Assistant config (no Home Assistant needed)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import Environment

HA_DIR = Path(__file__).resolve().parents[2] / "homeassistant"
RAW = "sensor.homeserver_weather_raw"


class _HaLoader(yaml.SafeLoader):
    """SafeLoader that keeps Home Assistant's `!include...` tags as plain strings."""


def _include(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> str:
    assert isinstance(node, yaml.ScalarNode)
    return f"!{suffix} {node.value}"


_HaLoader.add_multi_constructor("!", _include)


def _load(relative: str) -> Any:
    return yaml.load((HA_DIR / relative).read_text(), Loader=_HaLoader)  # noqa: S506 - SafeLoader subclass


@pytest.fixture(scope="session")
def package() -> dict[str, Any]:
    data = _load("packages/homeserver.yaml")
    assert isinstance(data, dict)
    return data


@pytest.fixture(scope="session")
def dashboard() -> dict[str, Any]:
    data = _load("dashboards/home.yaml")
    assert isinstance(data, dict)
    return data


@pytest.fixture(scope="session")
def configuration() -> dict[str, Any]:
    data = _load("configuration.yaml")
    assert isinstance(data, dict)
    return data


@pytest.fixture(scope="session")
def template_sensors(package: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Template entities keyed by unique_id."""
    out: dict[str, dict[str, Any]] = {}
    for block in package["template"]:
        for kind in ("sensor", "binary_sensor"):
            for entity in block.get(kind, []):
                out[entity["unique_id"]] = {**entity, "kind": kind}
    return out


@pytest.fixture
def render() -> Callable[..., str]:
    """Render an HA template string, faking `states()` and `state_attr()` for the raw sensor."""

    def _render(
        template: str, *, raw_state: str = "unavailable", attrs: dict[str, Any] | None = None
    ) -> str:
        env = Environment(autoescape=False)  # noqa: S701 - plain-text templates
        env.globals["states"] = lambda entity_id: raw_state if entity_id == RAW else "unknown"
        env.globals["state_attr"] = lambda entity_id, name: (
            (attrs or {}).get(name) if entity_id == RAW else None
        )
        return env.from_string(template).render().strip()

    return _render
