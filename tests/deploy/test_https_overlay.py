"""Static checks of the optional HTTPS overlay (compose.https.yaml + Caddy); no Docker needed."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OVERLAY = ROOT / "compose.https.yaml"


def _overlay() -> dict:
    return yaml.safe_load(OVERLAY.read_text())


def test_overlay_is_valid_yaml_with_caddy_proxying_to_app() -> None:
    data = _overlay()
    assert "caddy" in data["services"]
    assert "reverse_proxy app:8000" in (ROOT / "deploy/caddy/Caddyfile").read_text()


def test_no_inline_secrets() -> None:
    env = _overlay()["services"]["caddy"]["environment"]
    for value in env.values():
        assert re.fullmatch(r"\$\{[A-Z_]+:\?[^}]*\}", value), value
    caddyfile = (ROOT / "deploy/caddy/Caddyfile").read_text()
    assert "{env.CADDY_DNS_API_TOKEN}" in caddyfile
    assert "{$HOMESERVER_PUBLIC_HOST}" in caddyfile


def test_ports_bound_to_configured_host_not_all_interfaces() -> None:
    ports = _overlay()["services"]["caddy"]["ports"]
    assert ports
    for port in ports:
        assert str(port).startswith("${HOMESERVER_HOST:-127.0.0.1}:"), port
        assert "0.0.0.0" not in str(port)  # noqa: S104


def test_public_host_added_to_allowed_hosts() -> None:
    value = _overlay()["services"]["app"]["environment"]["HOMESERVER_ALLOWED_HOSTS"]
    assert "${HOMESERVER_PUBLIC_HOST:?" in value
    assert "${HOMESERVER_ALLOWED_HOSTS:-}" in value


def test_default_compose_is_untouched() -> None:
    base = (ROOT / "compose.yaml").read_text()
    assert "caddy" not in base.lower()
    assert "HOMESERVER_PUBLIC_HOST" not in base


def test_readme_section_and_env_example() -> None:
    assert "## HTTPS on the LAN (needed for Cast)" in (ROOT / "README.md").read_text()
    assert "compose.https.yaml" in (ROOT / ".env.example").read_text()


def test_overlay_trusts_only_the_caddy_service_as_proxy() -> None:
    env = _overlay()["services"]["app"]["environment"]
    assert env["HOMESERVER_TRUSTED_PROXY_HOSTS"] == "caddy"
