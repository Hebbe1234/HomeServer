from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_the_app_container_gets_the_parked_dark_launches() -> None:
    """Without the pass-through, parking in .env silently does nothing."""
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    env = compose["services"]["app"]["environment"]
    assert env["HOMESERVER_DARK_LAUNCH_PARKED"] == "${HOMESERVER_DARK_LAUNCH_PARKED:-}"
