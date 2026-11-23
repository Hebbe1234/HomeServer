#!/usr/bin/env bash
# Compose smoke check for Home Assistant: wait until it serves, onboard a throwaway user via the
# REST onboarding endpoints, then assert every HomeServer weather entity exists (not its value:
# the state may be "unavailable" in CI) and that the log shows no lovelace/dashboard errors.
# Needs a running compose stack (docker compose, curl, jq).
set -euo pipefail

HA_URL="${HA_URL:-http://127.0.0.1:8123}"
WAIT_SECONDS="${HA_WAIT_SECONDS:-180}"
CLIENT_ID="${HA_URL%/}/"

ENTITIES=(
  sensor.homeserver_weather_temperature
  sensor.homeserver_weather_wind
  sensor.homeserver_weather_condition
  sensor.homeserver_weather_as_of
  binary_sensor.homeserver_weather_stale
)

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

echo "Waiting up to ${WAIT_SECONDS}s for ${HA_URL}/manifest.json"
deadline=$((SECONDS + WAIT_SECONDS))
until curl -fsS -o /dev/null "${HA_URL}/manifest.json" 2>/dev/null; do
  if ((SECONDS >= deadline)); then
    fail "Home Assistant did not serve manifest.json within ${WAIT_SECONDS}s"
  fi
  sleep 3
done
echo "Home Assistant is serving"

password="ci-$(date +%s)-throwaway"
payload=$(jq -n --arg cid "$CLIENT_ID" --arg pw "$password" \
  '{client_id: $cid, name: "CI", username: "ci", password: $pw, language: "en"}')

# Onboarding may need a moment after the HTTP server is up; retry the user step.
code=""
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if resp=$(curl -fsS -X POST "${HA_URL}/api/onboarding/users" \
    -H 'Content-Type: application/json' -d "$payload" 2>/dev/null); then
    code=$(jq -r '.auth_code // empty' <<<"$resp")
    [ -n "$code" ] && break
  fi
  sleep 3
done
[ -n "$code" ] || fail "onboarding did not return an auth_code"

token=$(curl -fsS -X POST "${HA_URL}/auth/token" \
  --data-urlencode "grant_type=authorization_code" \
  --data-urlencode "code=${code}" \
  --data-urlencode "client_id=${CLIENT_ID}" | jq -r '.access_token // empty')
[ -n "$token" ] || fail "no access_token from /auth/token"

missing=0
for entity in "${ENTITIES[@]}"; do
  status=""
  # Template entities appear shortly after startup; allow a short grace period.
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
    status=$(curl -sS -o /dev/null -w '%{http_code}' \
      -H "Authorization: Bearer ${token}" "${HA_URL}/api/states/${entity}") || status=000
    [ "$status" = "200" ] && break
    sleep 5
  done
  if [ "$status" = "200" ]; then
    echo "ok: ${entity}"
  else
    echo "MISSING: ${entity} (HTTP ${status})" >&2
    missing=1
  fi
done
[ "$missing" = "0" ] || fail "weather entities missing"

if docker compose logs homeassistant 2>&1 | grep -iE 'lovelace|dashboard' | grep -iE 'error|exception|traceback|failed'; then
  fail "lovelace/dashboard errors in the Home Assistant log"
fi

echo "Home Assistant smoke check passed"
