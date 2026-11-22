#!/usr/bin/env bash
# Deploy a commit to the home server, rolling back if the health check never goes green.
# Usage: deploy.sh <sha>
# Env: DEPLOY_DIR (/opt/homeserver), HEALTH_URL, HEALTH_RETRIES (30), HEALTH_SLEEP (2).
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

cd "$DEPLOY_DIR"

# Read one KEY from .env without sourcing it (it holds secrets); last assignment wins,
# comments are ignored, surrounding quotes/whitespace/CR are stripped. Prints only the value.
env_value() {
  [ -f .env ] || return 0
  sed -n "s/^[[:space:]]*$1[[:space:]]*=//p" .env | tail -n 1 | tr -d '\r' |
    sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/"
}

if [ -z "${HEALTH_URL:-}" ]; then
  host=$(env_value HOMESERVER_HOST)
  port=$(env_value HOMESERVER_PORT)
  host="${host:-${HOMESERVER_HOST:-127.0.0.1}}"
  port="${port:-${HOMESERVER_PORT:-8000}}"
  [ "$host" = "0.0.0.0" ] && host=127.0.0.1
  HEALTH_URL="http://${host}:${port}/health"
fi

compose_up() {
  docker compose up -d --build --wait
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

prev=$(git rev-parse HEAD 2>/dev/null || true)
if [ -z "$prev" ]; then
  echo "no previous commit recorded in $DEPLOY_DIR; cannot guarantee rollback, refusing to deploy" >&2
  exit 1
fi

rollback() {
  echo "deploy of $sha failed; rolling back to $prev" >&2
  if git checkout --detach "$prev" && compose_up && healthy; then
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

if git checkout --detach "$sha" && compose_up && healthy; then
  echo "deployed $sha"
  exit 0
fi

rollback
exit 1
