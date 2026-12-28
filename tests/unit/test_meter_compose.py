from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "name",
    [
        "HOMESERVER_ELOVERBLIK_REFRESH_TOKEN",
        "HOMESERVER_ELOVERBLIK_METERING_POINT",
        "HOMESERVER_ELOVERBLIK_TOKEN_EXPIRES",
    ],
)
def test_compose_passes_the_eloverblik_setting_to_the_app(name: str) -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    assert compose["services"]["app"]["environment"][name] == f"${{{name}:-}}"
