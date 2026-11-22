#!/usr/bin/env bash
# Dump the HomeServer Postgres database to a gzipped file and prune old dumps.
# Env: DEPLOY_DIR (default /opt/homeserver), BACKUP_DIR (default /opt/homeserver-backups), KEEP (default 14).
# The credentials are expanded by the container's own shell; this script never reads .env.
set -euo pipefail
umask 077

DEPLOY_DIR=${DEPLOY_DIR:-/opt/homeserver}
BACKUP_DIR=${BACKUP_DIR:-/opt/homeserver-backups}
KEEP=${KEEP:-14}

case "$KEEP" in '' | *[!0-9]*) echo "KEEP must be a positive integer" >&2; exit 2 ;; esac
[ "$KEEP" -ge 1 ] || { echo "KEEP must be a positive integer" >&2; exit 2; }

mkdir -p "$BACKUP_DIR" # umask 077 makes new directories 0700
tmp=$(mktemp "$BACKUP_DIR/.homeserver-tmp.XXXXXX")
trap 'rm -f "$tmp"' EXIT

cd "$DEPLOY_DIR"
# shellcheck disable=SC2016 # expanded inside the container on purpose
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip >"$tmp"

[ -s "$tmp" ] && gzip -t "$tmp" && [ -n "$(gunzip -c "$tmp" | head -c 1)" ] ||
  { echo "backup failed: empty or invalid dump" >&2; exit 1; }

final="$BACKUP_DIR/homeserver-$(date +%Y%m%d-%H%M%S).sql.gz"
mv "$tmp" "$final"
chmod 0600 "$final"
echo "backup written: $final"

# Prune: keep the newest KEEP timestamped dumps (names sort chronologically). Only
# homeserver-YYYYmmdd-HHMMSS.sql.gz is considered, and the file just written is never deleted,
# even if the clock is behind and it sorts first. Operator-named files are neither pruned nor counted.
mapfile -t files < <(find "$BACKUP_DIR" -maxdepth 1 -type f \
  -name 'homeserver-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9].sql.gz' | sort)
excess=$((${#files[@]} - KEEP))
for f in "${files[@]}"; do
  [ "$excess" -gt 0 ] || break
  [ "$f" != "$final" ] || continue
  rm -f -- "$f"
  excess=$((excess - 1))
done
