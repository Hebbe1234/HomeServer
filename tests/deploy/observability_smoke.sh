#!/usr/bin/env bash
# CI smoke test of the observability stack (Loki + Promtail + Grafana) against the fixture agent logs.
# Run from the repo root after `docker compose -f compose.yaml -f compose.observability.yaml up -d`.
# Env: GRAFANA_ADMIN_USER, GRAFANA_ADMIN_PASSWORD (throwaway), GRAFANA_URL (default http://127.0.0.1:3000).
set -euo pipefail

GRAFANA_URL=${GRAFANA_URL:-http://127.0.0.1:3000}
USER_NAME=${GRAFANA_ADMIN_USER:-admin}
: "${GRAFANA_ADMIN_PASSWORD:?set a throwaway password}"
COMPOSE=(docker compose -f compose.yaml -f compose.observability.yaml)
DS_PROXY="$GRAFANA_URL/api/datasources/proxy/uid/loki-agent-logs/loki/api/v1"

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

wait_for() { # <description> <command...>
  local what=$1
  shift
  for _ in $(seq 1 60); do
    if "$@" >/dev/null 2>&1; then
      echo "ok: $what"
      return 0
    fi
    sleep 3
  done
  fail "timed out waiting for: $what"
}

loki_ready() { "${COMPOSE[@]}" exec -T loki wget -qO- http://127.0.0.1:3100/ready | grep -q '^ready'; }
grafana_healthy() { curl -fsS "$GRAFANA_URL/api/health" | grep -q '"database": *"ok"'; }

wait_for "Loki is ready" loki_ready
wait_for "Grafana is healthy" grafana_healthy

# Unauthenticated access is refused: the API answers 401, the dashboard page redirects to the login.
status=$(curl -sS -o /dev/null -w '%{http_code}' "$GRAFANA_URL/api/dashboards/uid/agent-runs")
[ "$status" = 401 ] || fail "anonymous API call returned $status, expected 401"
status=$(curl -sS -o /dev/null -w '%{http_code}' "$GRAFANA_URL/d/agent-runs")
[ "$status" = 302 ] || fail "anonymous dashboard page returned $status, expected 302 to /login"
echo "ok: anonymous access is rejected"

# The throwaway admin can log in and the dashboard is provisioned.
curl -fsS -u "$USER_NAME:$GRAFANA_ADMIN_PASSWORD" "$GRAFANA_URL/api/dashboards/uid/agent-runs" |
  grep -q '"uid": *"agent-runs"' || fail "dashboard agent-runs is not provisioned"
echo "ok: dashboard is provisioned and the admin login works"

# LogQL through the provisioned datasource: every fixture run is there with its job label and exit code.
count() { # <job> <exit code> -> number of runs in the last 6 hours
  curl -fsS -G -u "$USER_NAME:$GRAFANA_ADMIN_PASSWORD" "$DS_PROXY/query" \
    --data-urlencode "query=sum(count_over_time({job=\"$1\"} | exit_code=\"$2\" [6h]))" |
    python3 -I -c 'import json,sys
r=json.load(sys.stdin)["data"]["result"]
print(int(float(r[0]["value"][1])) if r else 0)'
}
fixtures_shipped() {
  [ "$(count implementer 0)" = 1 ] && [ "$(count implementer 1)" = 1 ] && [ "$(count implementer 124)" = 1 ] &&
    [ "$(count breakdown 0)" = 1 ] && [ "$(count breakdown 1)" = 1 ] && [ "$(count breakdown 124)" = 1 ] &&
    [ "$(count janitor 0)" = 1 ] && [ "$(count janitor 1)" = 1 ] && [ "$(count janitor 124)" = 1 ] &&
    [ "$(count merger 0)" = 1 ] && [ "$(count merger 1)" = 1 ] && [ "$(count merger 124)" = 1 ] &&
    [ "$(count ideas 0)" = 1 ] && [ "$(count ideas 1)" = 1 ] && [ "$(count ideas 124)" = 1 ] &&
    [ "$(count homework 0)" = 1 ] && [ "$(count homework 1)" = 1 ] && [ "$(count homework 124)" = 1 ] &&
    [ "$(count impact 0)" = 1 ] && [ "$(count impact 1)" = 1 ] && [ "$(count impact 124)" = 1 ] &&
    [ "$(count shipped-plain 0)" = 1 ] && [ "$(count shipped-plain 1)" = 1 ] && [ "$(count shipped-plain 124)" = 1 ]
}
wait_for "fixture runs are queryable with job and exit code (0, 1, 124)" fixtures_shipped
