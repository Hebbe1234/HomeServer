"""The scrubbed router fixture matches the shape documented in docs/router-source.md (#412)."""

import json
import re
from pathlib import Path

FIXTURE = Path(__file__).parent.parent / "fixtures" / "router" / "connected_devices_resp.json"
MAC = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")


def _devices() -> list[dict[str, str]]:
    body = json.loads(FIXTURE.read_text())
    assert body["resp_t"] == "connected_devices_resp"
    return [
        device
        for bridge in body["resp_body"]["connDevices"]
        for port in bridge["devices"]
        for device in port["device_list"]
    ]


def test_fixture_has_the_documented_fields() -> None:
    devices = _devices()
    assert len(devices) == 3
    for device in devices:
        assert set(device) == {"ipv4_addr", "mac_addr", "hostname", "dhcp"}
        assert MAC.match(device["mac_addr"])


def test_fixture_is_synthetic() -> None:
    for device in _devices():
        # Locally administered MACs and RFC 5737 documentation addresses only.
        assert device["mac_addr"].startswith("02:00:00:")
        assert device["ipv4_addr"].startswith("192.0.2.")
