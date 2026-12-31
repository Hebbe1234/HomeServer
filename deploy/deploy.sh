#!/usr/bin/env bash
# Deploy a commit to the home server, rolling back if the health check never goes green.
# Usage: deploy.sh <sha>
# Env: DEPLOY_DIR (/opt/homeserver), HEALTH_URL, HEALTH_RETRIES (30), HEALTH_SLEEP (2).
# DEPLOY_PULL=1 also refreshes base images (docker compose build --pull) before the new build.
# BACKUP_SCRIPT overrides the pre-deploy backup (default $DEPLOY_DIR/deploy/backup.sh); its failure aborts.
# Never touches .env or the database volume.
set -euo pipefail

sha="${1:-}"
if [ -z "$sha" ]; then
  echo "usage: deploy.sh <sha>" >&2
  exit 2
fi
# Only a hex commit id: rejects options (--force), branch names and refs that never passed CI.
if ! [[ $sha =~ ^[0-9a-f]{7,40}$ ]]; then
  echo "invalid sha: expected 7-40 hex characters" >&2
  exit 2
fi

DEPLOY_DIR="${DEPLOY_DIR:-/opt/homeserver}"
HEALTH_RETRIES="${HEALTH_RETRIES:-30}"
HEALTH_SLEEP="${HEALTH_SLEEP:-2}"
DEPLOY_PULL="${DEPLOY_PULL:-}"
BACKUP_SCRIPT="${BACKUP_SCRIPT:-$DEPLOY_DIR/deploy/backup.sh}"

cd "$DEPLOY_DIR"

# One deploy at a time: a second concurrent run exits before touching git or compose.
exec 9>"$DEPLOY_DIR/.deploy.lock"
if ! flock -n 9; then
  echo "another deploy is running (lock $DEPLOY_DIR/.deploy.lock); nothing deployed" >&2
  exit 1
fi

# Preflight, before anything changes: .env must exist and the compose config must be valid.
if [ ! -f .env ]; then
  echo "missing $DEPLOY_DIR/.env; create it (see .env.example) before deploying; nothing deployed" >&2
  exit 1
fi
if ! docker compose config -q; then
  echo "docker compose config failed (see error above); nothing deployed" >&2
  exit 1
fi

# Read one KEY from .env without sourcing it (it holds secrets), the way compose does: an optional
# leading `export ` is accepted, the last assignment wins, comment lines are ignored. A quoted value
# keeps everything inside its quotes (including #); an unquoted value loses a trailing whitespace+#
# comment. CR and surrounding whitespace are stripped. Prints only the value.
env_value() {
  [ -f .env ] || return 0
  local line last="" found=0 v
  local re="^[[:space:]]*(export[[:space:]]+)?$1[[:space:]]*=(.*)\$"
  local dq='^"([^"]*)"' sq="^'([^']*)'"
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    if [[ $line =~ $re ]]; then
      last=${BASH_REMATCH[2]}
      found=1
    fi
  done <.env
  [ "$found" -eq 1 ] || return 0
  v=${last#"${last%%[![:space:]]*}"}
  if [[ $v =~ $dq ]]; then
    v=${BASH_REMATCH[1]}
  elif [[ $v =~ $sq ]]; then
    v=${BASH_REMATCH[1]}
  else
    v=${v%%[[:space:]]#*}
    v=${v%"${v##*[![:space:]]}"}
  fi
  printf '%s\n' "$v"
}

if [ -z "${HEALTH_URL:-}" ]; then
  host=$(env_value HOMESERVER_HOST)
  port=$(env_value HOMESERVER_PORT)
  host="${host:-${HOMESERVER_HOST:-127.0.0.1}}"
  port="${port:-${HOMESERVER_PORT:-8000}}"
  [ "$host" = "0.0.0.0" ] && host=127.0.0.1
  HEALTH_URL="http://${host}:${port}/health"
fi

# The whole stack first. If that fails, the hub still has to run: start the app (and the database it
# needs) on its own, then every other service one by one (with one retry), so a broken side service
# cannot keep the rest down. Returns 1 when the app does not start, 3 when the app is up but a side
# service is not.
compose_up() {
  local service failed=""
  docker compose up -d --build --remove-orphans --wait --wait-timeout 300 && return 0
  echo "warning: the full stack did not start; starting the hub on its own" >&2
  docker compose up -d --build --wait --wait-timeout 300 app || return 1
  for service in $(docker compose config --services); do
    docker compose up -d --wait --wait-timeout 60 "$service" ||
      docker compose up -d --wait --wait-timeout 60 "$service" ||
      failed="$failed $service"
  done
  [ -z "$failed" ] && return 0
  echo "the hub is up, but these services are not started:$failed" >&2
  return 3
}

healthy() {
  local i body
  for ((i = 1; i <= HEALTH_RETRIES; i++)); do
    if body=$(curl -fsS --connect-timeout 2 --max-time 5 "$HEALTH_URL" 2>/dev/null) && [[ "$body" == *'"db":"up"'* ]]; then
      return 0
    fi
    sleep "$HEALTH_SLEEP"
  done
  return 1
}

# git's own error is left visible. If git cannot read the repository at all (typically "dubious
# ownership" because this ran as the wrong user) say so; only a repository without commits gets the
# "no previous commit" message.
if ! prev=$(git rev-parse HEAD) || [ -z "$prev" ]; then
  if git rev-parse --git-dir >/dev/null 2>&1; then
    echo "no previous commit recorded in $DEPLOY_DIR; cannot guarantee rollback, refusing to deploy" >&2
  else
    echo "cannot read the git repository in $DEPLOY_DIR (see git's error above). Run deploys and compose commands as the runner user, never as root: sudo -u homeserver-runner bash $DEPLOY_DIR/deploy/deploy.sh <sha>" >&2
  fi
  exit 1
fi

rollback() {
  local rc=0
  echo "deploy of $sha failed; rolling back to $prev" >&2
  if ! git checkout --detach "$prev"; then
    rc=1
  else
    compose_up || rc=$?
  fi
  # A side service that is still down (3) does not make the hub's rollback a failure.
  if { [ "$rc" -eq 0 ] || [ "$rc" -eq 3 ]; } && healthy; then
    echo "rolled back to $prev"
  else
    echo "ROLLBACK FAILED: $DEPLOY_DIR is in an unknown state, manual intervention required" >&2
  fi
}

# Nothing has changed yet, so failing here needs no rollback.
git fetch --all --prune
if ! full=$(git rev-parse --verify --quiet "${sha}^{commit}") || [ -z "$full" ]; then
  echo "commit $sha not found after fetch; nothing deployed" >&2
  exit 1
fi
sha="$full"

# Never deploy something that is not on master, and never downgrade: a late CI run for an older
# push (or a re-run of an old workflow) must not replace a newer deployed commit.
if ! git merge-base --is-ancestor "$sha" origin/master; then
  echo "commit $sha is not on origin/master; nothing deployed" >&2
  exit 1
fi
if [ "$sha" != "$prev" ] && git merge-base --is-ancestor "$sha" "$prev"; then
  echo "commit $sha is older than the deployed commit $prev; nothing deployed"
  exit 0
fi

# A brand-new server has nothing to back up: no compose container and no compose volume exists yet,
# and the backup would only wait for a database that this very deploy is about to create. Any leftover
# container or volume (even a stopped stack) counts as existing data and is backed up as usual.
first_deploy() {
  local project="${COMPOSE_PROJECT_NAME:-$(basename "$DEPLOY_DIR")}"
  [ -z "$(docker compose ps -aq 2>/dev/null)" ] &&
    [ -z "$(docker volume ls -q --filter "label=com.docker.compose.project=$project" 2>/dev/null)" ]
}

# Dump the database before anything changes so a migration can be restored; no backup, no deploy.
if first_deploy; then
  echo "first deploy: no existing containers or volumes, skipping the pre-deploy backup" >&2
elif ! bash "$BACKUP_SCRIPT"; then
  echo "backup failed; nothing deployed" >&2
  exit 1
fi

pull_images() {
  [ "$DEPLOY_PULL" = 1 ] || return 0
  docker compose build --pull
}

# Keep the Grafana view's source whitelist in step with the deployed code: it lives in the database,
# so a new source's panels would otherwise show "No data" until someone re-ran the reader script.
# Skipped when the view does not exist (observability never set up). Never fails a healthy deploy.
apply_grafana_view() {
  local sql=deploy/grafana-view.sql exists
  [ -f "$sql" ] || return 0
  exists=$(docker compose exec -T db sh -c 'psql -At -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT to_regclass('"'"'public.grafana_records'"'"') IS NOT NULL"' 2>/dev/null) || return 0
  [ "$exists" = t ] || return 0
  docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <"$sql" >/dev/null ||
    echo "warning: grafana view refresh failed (panels for new sources may show No data; run deploy/grafana-db-reader.sh)" >&2
}

# A docker size such as "2.5GB" as bytes; empty or unreadable is 0.
to_bytes() {
  awk -v t="${1:-0}" 'BEGIN {
    match(t, /[A-Za-z]+$/); u = tolower(substr(t, RSTART)); n = t + 0
    if (u == "kb") n *= 1000; else if (u == "mb") n *= 1000^2; else if (u == "gb") n *= 1000^3; else if (u == "tb") n *= 1000^4
    else if (u == "kib") n *= 1024; else if (u == "mib") n *= 1024^2; else if (u == "gib") n *= 1024^3; else if (u == "tib") n *= 1024^4
    printf "%.0f", n }' || echo 0
}

# Prune the build cache when it is over BUILD_CACHE_CAP_GB (default 10; 0 disables). Never fails a
# good deploy. By age, not size: --keep-storage and --max-used-space free nothing on the server.
prune_build_cache() {
  local cap out total bytes used
  cap=$(env_value BUILD_CACHE_CAP_GB)
  [[ $cap =~ ^[0-9]+$ ]] || cap=10
  [ "$cap" -gt 0 ] || return 0
  used=$(to_bytes "$(docker buildx du | awk '/^Total:/ {print $2}' | tail -n 1)")
  if [ "$used" -le $((cap * 1000000000)) ]; then
    echo "build cache under cap: $used bytes"
    return 0
  fi
  if ! out=$(docker builder prune -f --all --filter until=48h); then
    echo "warning: docker builder prune failed (build cache is not reclaimed)" >&2
    return 0
  fi
  total=$(printf '%s\n' "$out" | awk '/^Total:/ {print $2}' | tail -n 1)
  bytes=$(to_bytes "$total")
  echo "pruned build cache: ${bytes:-0} bytes"
}

if git checkout --detach "$sha" && pull_images && compose_up && healthy; then
  apply_grafana_view
  echo "deployed $sha"
  # Reclaim the dangling image the rebuild left behind; never fails a good deploy.
  docker image prune -f >/dev/null || echo "warning: docker image prune failed (disk is not reclaimed)" >&2
  prune_build_cache || true
  exit 0
fi

rollback
exit 1
