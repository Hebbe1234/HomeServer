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

DEPLOY_DIR="${DEPLOY_DIR:-/opt/homeserver}"
HEALTH_RETRIES="${HEALTH_RETRIES:-30}"
HEALTH_SLEEP="${HEALTH_SLEEP:-2}"

cd "$DEPLOY_DIR"

if [ -z "${HEALTH_URL:-}" ]; then
  port=""
  if [ -f .env ]; then
    # Read the port without sourcing the file (it may hold secrets / arbitrary text).
    port=$(sed -n 's/^HOMESERVER_PORT=//p' .env | tail -n 1 | tr -d '"'"'"'\r ')
  fi
  HEALTH_URL="http://127.0.0.1:${port:-${HOMESERVER_PORT:-8000}}/health"
fi

compose_up() {
  docker compose up -d --build --wait
}

healthy() {
  local i body
  for ((i = 1; i <= HEALTH_RETRIES; i++)); do
    if body=$(curl -fsS "$HEALTH_URL" 2>/dev/null) && [[ "$body" == *'"db":"up"'* ]]; then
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

if git fetch --all --prune && git checkout --detach "$sha" && compose_up && healthy; then
  echo "deployed $sha"
  exit 0
fi

rollback
exit 1
