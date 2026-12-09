#!/usr/bin/env bash
# Dump the HomeServer Postgres database, then prune old backups.
# Env: DEPLOY_DIR (default /opt/homeserver), BACKUP_DIR (default /opt/homeserver-backups), KEEP (default 14),
# WAIT_TIMEOUT seconds to wait for the db to accept connections (default 120), WAIT_INTERVAL poll seconds (default 3).
# ARCHIVE_DIR (default /opt/homeserver-archive) holds the local copies of Instapaper pages: it is
# tarred next to the dump while its size is at most ARCHIVE_MAX_BYTES (default 10 GB), otherwise skipped.
# SIZE_LOG (default $BACKUP_DIR/backup-sizes.log) gets one line per backup (time, dump size, seconds,
# archive size) for the hub's data-diet source; it is trimmed to SIZE_LOG_KEEP (default 400) lines.
# The credentials are expanded by the container's own shell; this script never reads .env.
set -euo pipefail
umask 077

DEPLOY_DIR=${DEPLOY_DIR:-/opt/homeserver}
BACKUP_DIR=${BACKUP_DIR:-/opt/homeserver-backups}
KEEP=${KEEP:-14}
WAIT_TIMEOUT=${WAIT_TIMEOUT:-120}
WAIT_INTERVAL=${WAIT_INTERVAL:-3}
ARCHIVE_DIR=${ARCHIVE_DIR:-/opt/homeserver-archive}
ARCHIVE_MAX_BYTES=${ARCHIVE_MAX_BYTES:-10000000000}
SIZE_LOG=${SIZE_LOG:-$BACKUP_DIR/backup-sizes.log}
SIZE_LOG_KEEP=${SIZE_LOG_KEEP:-400}

case "$KEEP" in '' | *[!0-9]*) echo "KEEP must be a positive integer" >&2; exit 2 ;; esac
[ "$KEEP" -ge 1 ] || { echo "KEEP must be a positive integer" >&2; exit 2; }

mkdir -p "$BACKUP_DIR"
# The directory is listable (the app container checks the newest dump's age); the dumps themselves
# stay 0600 (umask 077), so only their names and times are visible.
chmod 0755 "$BACKUP_DIR"
tmp=$(mktemp "$BACKUP_DIR/.homeserver-tmp.XXXXXX")
trap 'rm -f "$tmp"' EXIT

cd "$DEPLOY_DIR"

# At boot the timer can fire before the db container is healthy: wait for it instead of failing at once.
waited=0
# shellcheck disable=SC2016 # expanded inside the container on purpose
until docker compose exec -T db sh -c 'pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >/dev/null 2>&1; do
  if [ "$waited" -ge "$WAIT_TIMEOUT" ]; then
    echo "backup failed: database not ready after ${WAIT_TIMEOUT}s" >&2
    exit 1
  fi
  sleep "$WAIT_INTERVAL"
  waited=$((waited + WAIT_INTERVAL))
done

started=$(date +%s)
# shellcheck disable=SC2016 # expanded inside the container on purpose
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip >"$tmp"

[ -s "$tmp" ] && gzip -t "$tmp" && [ -n "$(gunzip -c "$tmp" | head -c 1)" ] ||
  { echo "backup failed: empty or invalid dump" >&2; exit 1; }

stamp=$(date +%Y%m%d-%H%M%S)
final="$BACKUP_DIR/homeserver-$stamp.sql.gz"
mv "$tmp" "$final"
chmod 0600 "$final"
echo "backup written: $final"
dump_seconds=$(($(date +%s) - started))
dump_bytes=$(stat -c %s "$final")

# The archive of saved pages: included only while it fits the cap; a problem here never fails the
# database backup that was just written.
archive_final=""
if [ -d "$ARCHIVE_DIR" ]; then
  archive_size=$(find "$ARCHIVE_DIR" -type f -printf '%s\n' | awk '{s+=$1} END {print s+0}')
  if [ "$archive_size" -gt "$ARCHIVE_MAX_BYTES" ]; then
    echo "archive backup skipped: $archive_size bytes is over the cap of $ARCHIVE_MAX_BYTES" >&2
  else
    archive_tmp=$(mktemp "$BACKUP_DIR/.homeserver-tmp.XXXXXX")
    if tar -czf "$archive_tmp" -C "$ARCHIVE_DIR" . && gzip -t "$archive_tmp"; then
      archive_final="$BACKUP_DIR/archive-$stamp.tar.gz"
      mv "$archive_tmp" "$archive_final"
      chmod 0600 "$archive_final"
      echo "archive backup written: $archive_final"
    else
      rm -f "$archive_tmp"
      echo "archive backup skipped: tar failed" >&2
    fi
  fi
fi

# Size log: a problem here never fails the backup that was just written.
append_size_log() {
  local line="$1" kept
  printf '%s\n' "$line" >>"$SIZE_LOG" || return 1
  kept=$(mktemp "$BACKUP_DIR/.homeserver-tmp.XXXXXX") || return 1
  if tail -n "$SIZE_LOG_KEEP" "$SIZE_LOG" >"$kept"; then
    cat "$kept" >"$SIZE_LOG"
  fi
  rm -f "$kept"
  chmod 0644 "$SIZE_LOG" 2>/dev/null || true
}
archive_bytes=""
[ -z "$archive_final" ] || archive_bytes=" archive_bytes=$(stat -c %s "$archive_final")"
append_size_log "$(date -u +%Y-%m-%dT%H:%M:%SZ) dump_bytes=$dump_bytes seconds=$dump_seconds$archive_bytes" ||
  echo "size log not written: $SIZE_LOG" >&2

# Prune: keep the newest KEEP timestamped backups per kind (names sort chronologically). Only
# <prefix>-YYYYmmdd-HHMMSS.<ext> is considered, and the file just written is never deleted,
# even if the clock is behind and it sorts first. Operator-named files are neither pruned nor counted.
prune() { # prefix extension just-written-file
  local files excess f
  mapfile -t files < <(find "$BACKUP_DIR" -maxdepth 1 -type f \
    -name "$1-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9].$2" | sort)
  excess=$((${#files[@]} - KEEP))
  for f in "${files[@]}"; do
    [ "$excess" -gt 0 ] || break
    [ "$f" != "$3" ] || continue
    rm -f -- "$f"
    excess=$((excess - 1))
  done
}
prune homeserver sql.gz "$final"
prune archive tar.gz "$archive_final"
