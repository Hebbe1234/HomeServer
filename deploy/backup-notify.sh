#!/usr/bin/env bash
# Run by homeserver-backup-failed.service when the backup unit has finally failed.
# Always logs to the journal (stderr); optionally runs $BACKUP_NOTIFY_CMD (set in
# /etc/homeserver/backup-notify.env). A failing notify command never fails this script.
set -uo pipefail

echo "homeserver backup failed: see 'journalctl -u homeserver-backup.service'" >&2
if [ -n "${BACKUP_NOTIFY_CMD:-}" ]; then
  bash -c "$BACKUP_NOTIFY_CMD" || echo "notify command failed (exit $?)" >&2
fi
exit 0
