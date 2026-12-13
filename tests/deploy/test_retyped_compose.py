"""Retyped stays off unless the owner sets the flag in .env, and the flag must reach the app."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_retyped_flag_is_passed_through_and_off_by_default() -> None:
    env = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]["app"]["environment"]
    assert env["HOMESERVER_RETYPED_ENABLED"] == "${HOMESERVER_RETYPED_ENABLED:-false}"
