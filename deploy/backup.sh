#!/usr/bin/env bash
# Dump the HomeServer Postgres database and archive the Home Assistant config volume, then prune old backups.
# Env: DEPLOY_DIR (default /opt/homeserver), BACKUP_DIR (default /opt/homeserver-backups), KEEP (default 14),
# WAIT_TIMEOUT seconds to wait for the db to accept connections (default 120), WAIT_INTERVAL poll seconds (default 3).
# The credentials are expanded by the container's own shell; this script never reads .env.
set -euo pipefail
umask 077

DEPLOY_DIR=${DEPLOY_DIR:-/opt/homeserver}
BACKUP_DIR=${BACKUP_DIR:-/opt/homeserver-backups}
KEEP=${KEEP:-14}
WAIT_TIMEOUT=${WAIT_TIMEOUT:-120}
WAIT_INTERVAL=${WAIT_INTERVAL:-3}

case "$KEEP" in '' | *[!0-9]*) echo "KEEP must be a positive integer" >&2; exit 2 ;; esac
[ "$KEEP" -ge 1 ] || { echo "KEEP must be a positive integer" >&2; exit 2; }

mkdir -p "$BACKUP_DIR" # umask 077 makes new directories 0700
tmp=$(mktemp "$BACKUP_DIR/.homeserver-tmp.XXXXXX")
ha_tmp=$(mktemp "$BACKUP_DIR/.homeserver-tmp.XXXXXX")
trap 'rm -f "$tmp" "$ha_tmp"' EXIT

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

# shellcheck disable=SC2016 # expanded inside the container on purpose
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip >"$tmp"

[ -s "$tmp" ] && gzip -t "$tmp" && [ -n "$(gunzip -c "$tmp" | head -c 1)" ] ||
  { echo "backup failed: empty or invalid dump" >&2; exit 1; }

# Home Assistant state (onboarding, users, entity registry) lives in the ha_config volume. The repo-owned
# config bind mounts and the recorder database (history is rebuilt from the hub) are left out. A stack
# without a homeassistant container (older deploys) skips this step with a warning.
have_ha=0
if [ -n "$(docker compose ps -q homeassistant 2>/dev/null)" ]; then
  docker compose exec -T homeassistant tar -czf - -C /config \
    --exclude=./configuration.yaml --exclude=./packages --exclude=./dashboards \
    --exclude='./home-assistant_v2.db*' --exclude='./home-assistant.log*' . >"$ha_tmp"
  if ! { [ -s "$ha_tmp" ] && gzip -t "$ha_tmp" && tar -tzf "$ha_tmp" >/dev/null; }; then
    echo "backup failed: empty or invalid homeassistant archive" >&2
    exit 1
  fi
  have_ha=1
else
  echo "warning: homeassistant container not found; skipping ha_config backup" >&2
fi

stamp=$(date +%Y%m%d-%H%M%S)
final="$BACKUP_DIR/homeserver-$stamp.sql.gz"
mv "$tmp" "$final"
chmod 0600 "$final"
echo "backup written: $final"
ha_final=""
if [ "$have_ha" -eq 1 ]; then
  ha_final="$BACKUP_DIR/homeassistant-$stamp.tar.gz"
  mv "$ha_tmp" "$ha_final"
  chmod 0600 "$ha_final"
  echo "backup written: $ha_final"
fi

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
[ -z "$ha_final" ] || prune homeassistant tar.gz "$ha_final"
