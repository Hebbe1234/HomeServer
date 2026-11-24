"""The app sees the host backup directory read-only (for the backup freshness check)."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_app_mounts_backups_read_only() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    volumes = compose["services"]["app"]["volumes"]
    assert "${HOMESERVER_BACKUP_DIR:-/opt/homeserver-backups}:/backups:ro" in volumes
    assert all(v.endswith(":ro") for v in volumes if ":/backups" in v)
