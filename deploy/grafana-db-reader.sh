#!/usr/bin/env bash
# Create or update the read-only Postgres role Grafana uses to chart hub data. Idempotent.
# Env: GRAFANA_DB_PASSWORD (required; the role's password), DEPLOY_DIR (default /opt/homeserver).
# Run on the server, for example:
#   read -rs GRAFANA_DB_PASSWORD && export GRAFANA_DB_PASSWORD && bash /opt/homeserver/deploy/grafana-db-reader.sh
# The view definition lives in deploy/grafana-view.sql (deploy.sh refreshes it on every deploy).
# The role (grafana_ro) can only read the view grafana_records (sources weather, weather_forecast, todoist, electricity,
# server, ..., checkin without its note text) and the table source_status; everything else (records, oauth_token, ...) is revoked.
# The password travels through stdin only: never on a command line, never logged. The database
# credentials are expanded by the container's own shell; this script never reads .env.
set -euo pipefail
umask 077

DEPLOY_DIR=${DEPLOY_DIR:-/opt/homeserver}

if [ -z "${GRAFANA_DB_PASSWORD:-}" ]; then
  echo "GRAFANA_DB_PASSWORD must be set and not empty" >&2
  exit 2
fi
case "$GRAFANA_DB_PASSWORD" in
  *$'\n'* | *$'\r'*) echo "GRAFANA_DB_PASSWORD must be a single line" >&2; exit 2 ;;
esac

# Quote for a SQL string literal (standard_conforming_strings is on): double every single quote.
pw=${GRAFANA_DB_PASSWORD//\'/\'\'}

cd "$DEPLOY_DIR"

if [ ! -f deploy/grafana-view.sql ]; then
  echo "missing $DEPLOY_DIR/deploy/grafana-view.sql" >&2
  exit 1
fi

# shellcheck disable=SC2016 # expanded inside the container on purpose
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<SQL
SELECT 'CREATE ROLE grafana_ro LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'grafana_ro')
\gexec
ALTER ROLE grafana_ro WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD '${pw}';

$(cat deploy/grafana-view.sql)

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM grafana_ro;
GRANT USAGE ON SCHEMA public TO grafana_ro;
GRANT SELECT ON grafana_records, source_status, grafana_auth_events, grafana_auth_tokens, grafana_auth_sessions, grafana_whats_on_run_stat, grafana_welfare_state, grafana_source_run, grafana_tripwire, grafana_capture, grafana_claim, grafana_field_fill, grafana_novelty_snapshot, grafana_mcp_exposure, grafana_wish_event, grafana_taste_decision, grafana_climate_normal, grafana_ship_sample, grafana_pruning_answer, grafana_papercut, grafana_papercut_cluster, grafana_fact_confirmation, grafana_shelf_trim_removal, grafana_box_pet_day, grafana_company_week, grafana_almanac_entry, grafana_series_answer, grafana_recipe, grafana_meal_plan, grafana_hub_task, grafana_tap_event, grafana_contrarian_pick, grafana_backlog_index, grafana_backlog_search, grafana_context_read, grafana_triage_stop, grafana_trip, grafana_trip_booking TO grafana_ro;
SQL
echo "grafana_ro is ready (read-only: grafana_records, source_status, grafana_auth_*)"
