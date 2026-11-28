"""A deploy must never switch authentication on by itself and lock the kitchen tablets out."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _env() -> dict[str, str]:
    return yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]["app"]["environment"]


def test_enforcement_is_off_unless_the_owner_sets_it() -> None:
    assert _env()["HOMESERVER_AUTH_ENFORCE"] == "${HOMESERVER_AUTH_ENFORCE:-false}"


def test_trusted_networks_default_to_nobody() -> None:
    env = _env()
    assert env["HOMESERVER_TRUSTED_NETWORKS"] == "${HOMESERVER_TRUSTED_NETWORKS:-}"
    assert env["HOMESERVER_UNTRUSTED_ADDRESSES"] == "${HOMESERVER_UNTRUSTED_ADDRESSES:-}"


def test_sign_in_settings_are_passed_through_and_empty_by_default() -> None:
    env = _env()
    for name in ("AUTH_REDIRECT_URI", "OWNER_EMAILS", "OWNER_SUB"):
        assert env[f"HOMESERVER_{name}"] == f"${{HOMESERVER_{name}:-}}"
