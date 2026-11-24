"""The app sees the host backup directory read-only (for the backup freshness check)."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_app_mounts_backups_read_only() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    volumes = compose["services"]["app"]["volumes"]
    assert "${HOMESERVER_BACKUP_DIR:-/opt/homeserver-backups}:/backups:ro" in volumes
    assert all(v.endswith(":ro") for v in volumes if ":/backups" in v)


def test_backup_unit_can_read_the_runners_docker_compose_plugin() -> None:
    # `docker compose` is a per-user plugin under /home/homeserver-runner/.docker. With
    # ProtectHome=true the nightly backup could not find it and failed ("unknown shorthand flag").
    unit = (ROOT / "deploy" / "homeserver-backup.service").read_text()
    assert "ProtectHome=read-only" in unit
    assert "ProtectHome=true" not in unit
