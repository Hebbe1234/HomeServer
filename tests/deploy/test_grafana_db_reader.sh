#!/usr/bin/env bash
# Tests for deploy/grafana-db-reader.sh. Run: bash tests/deploy/test_grafana_db_reader.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

# shellcheck disable=SC2016 # literal $ expected
PW='pw-with-quote-'"'"'-and-$dollar-123'

setup_reader_env() {
  setup_env
  export SQL_FILE="$TMP/stdin.sql"
  : >"$SQL_FILE"
  cat >"$TMP/bin/docker" <<'STUB'
#!/usr/bin/env bash
echo "docker $*" >>"$LOG"
echo "cwd $PWD" >>"$LOG"
[ -z "${DOCKER_FAIL:-}" ] || { echo "service db is not running" >&2; exit 1; }
cat >>"$SQL_FILE"
STUB
  chmod +x "$TMP/bin/docker"
  unset DOCKER_FAIL GRAFANA_DB_PASSWORD
}

run_reader() {
  set +e
  bash "$REPO_ROOT/deploy/grafana-db-reader.sh" "$@" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  export RC
  set -e
}

sql_has() { grep -qE -- "$1" "$SQL_FILE" || fail "sql missing: $1"; }

test_creates_role_view_and_grants() {
  export GRAFANA_DB_PASSWORD="$PW"
  run_reader
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  sql_has "CREATE ROLE grafana_ro" || return 1
  sql_has "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION" || return 1
  sql_has "CREATE OR REPLACE VIEW grafana_records" || return 1
  sql_has "'weather', 'todoist', 'electricity', 'server', 'fuel', 'library', 'github', 'garmin', 'instapaper', 'ynab', 'network', 'whats_on', 'checkin', 'commute', 'claude_usage', 'storygraph', 'letterboxd', 'jellyfin', 'weather_forecast', 'runway', 'space_weather', 'spoken_brief', 'ui_engagement', 'pencilled', 'nature', 'vault', 'light', 'streaming', 'arr', 'fjord', 'edition', 'climate', 'inflation', 'data_diet', 'agent_runs', 'guest_mode', 'meter', 'line', 'dark_launches'" || return 1
  sql_has "payload - 'note'" || return 1
  sql_has "GRANT SELECT ON grafana_records, source_status, grafana_auth_events, grafana_auth_tokens, grafana_auth_sessions, grafana_whats_on_run_stat, grafana_welfare_state, grafana_source_run, grafana_tripwire, grafana_capture, grafana_claim, grafana_field_fill, grafana_novelty_snapshot, grafana_mcp_exposure, grafana_wish_event, grafana_taste_decision, grafana_climate_normal, grafana_ship_sample, grafana_pruning_answer, grafana_papercut, grafana_papercut_cluster, grafana_fact_confirmation, grafana_shelf_trim_removal, grafana_box_pet_day, grafana_company_week, grafana_almanac_entry, grafana_series_answer, grafana_recipe, grafana_meal_plan, grafana_hub_task, grafana_tap_event, grafana_contrarian_pick, grafana_backlog_index, grafana_backlog_search, grafana_context_read, grafana_triage_stop, grafana_trip, grafana_trip_booking TO grafana_ro" || return 1
  sql_has "CREATE OR REPLACE VIEW grafana_auth_events" || return 1
  sql_has "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM grafana_ro" || return 1
  assert_log_has "^cwd $DEPLOY_DIR$" || return 1
  # the revoke comes before the grants, so nothing else stays readable
  local r g
  r=$(grep -n "REVOKE ALL ON ALL TABLES" "$SQL_FILE" | head -1 | cut -d: -f1)
  g=$(grep -n "^GRANT SELECT ON" "$SQL_FILE" | head -1 | cut -d: -f1)
  [ "$r" -lt "$g" ] || fail "revoke must precede grant" || return 1
  ! grep -qE "GRANT .*(records|oauth_token)" <(grep -v grafana_records "$SQL_FILE") || fail "grants on a base table" || return 1
}

test_view_comes_from_the_shared_sql_file() {
  export GRAFANA_DB_PASSWORD="$PW"
  run_reader
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  # deploy.sh refreshes the view from the same file, so the two can never drift apart
  grep -qF -- "$(grep -v '^--' "$REPO_ROOT/deploy/grafana-view.sql" | sed '/^$/d' | head -1)" "$SQL_FILE" || fail "reader does not embed grafana-view.sql" || return 1
  ! grep -q "CREATE OR REPLACE VIEW" "$REPO_ROOT/deploy/grafana-db-reader.sh" || fail "view still duplicated in the reader script" || return 1
}

test_missing_view_file_fails_before_touching_the_database() {
  export GRAFANA_DB_PASSWORD="$PW"
  rm "$DEPLOY_DIR/deploy/grafana-view.sql"
  run_reader
  [ "$RC" -ne 0 ] || fail "expected a non-zero exit" || return 1
  grep -q "grafana-view.sql" "$TMP/err" || fail "error should name the file" || return 1
  assert_log_lacks 'docker' || return 1
}

test_password_never_in_arguments_or_output() {
  export GRAFANA_DB_PASSWORD="$PW"
  run_reader
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  ! grep -qF -- "pw-with-quote" "$LOG" "$TMP/out" "$TMP/err" || fail "password leaked to args or output" || return 1
  # it reaches the database through stdin, with the single quote doubled
  grep -qF -- "PASSWORD 'pw-with-quote-''-and-\$dollar-123'" "$SQL_FILE" || fail "password not set via stdin" || return 1
}

test_fails_clearly_when_password_empty() {
  export GRAFANA_DB_PASSWORD=""
  run_reader
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  grep -q 'GRAFANA_DB_PASSWORD' "$TMP/err" || fail "no clear message" || return 1
  assert_log_lacks "^docker" || return 1
}

test_fails_when_password_unset() {
  run_reader
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  grep -q 'GRAFANA_DB_PASSWORD' "$TMP/err" || fail "no clear message" || return 1
}

test_rejects_newline_in_password() {
  export GRAFANA_DB_PASSWORD=$'abc\nDROP TABLE records;--'
  run_reader
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_log_lacks "^docker" || return 1
}

test_runs_twice_and_password_change_works() {
  export GRAFANA_DB_PASSWORD="first-pw"
  run_reader
  [ "$RC" -eq 0 ] || fail "first run failed" || return 1
  export GRAFANA_DB_PASSWORD="second-pw"
  run_reader
  [ "$RC" -eq 0 ] || fail "second run failed" || return 1
  # idempotent: the role is only created when missing, the password is always (re)set
  sql_has "WHERE NOT EXISTS \(SELECT FROM pg_roles WHERE rolname = 'grafana_ro'\)" || return 1
  [ "$(grep -c "PASSWORD 'second-pw'" "$SQL_FILE")" -eq 1 ] || fail "second password not applied" || return 1
}

test_does_not_read_env_file() {
  echo "POSTGRES_PASSWORD=canary-s3cr3t" >"$DEPLOY_DIR/.env"
  export GRAFANA_DB_PASSWORD="x-pw"
  run_reader
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  ! grep -rq canary-s3cr3t "$TMP/out" "$TMP/err" "$LOG" "$SQL_FILE" || fail "canary leaked" || return 1
  # shellcheck disable=SC2016 # literal $ expected
  assert_log_has 'psql .*-U "\$POSTGRES_USER" -d "\$POSTGRES_DB"' || return 1
}

test_fails_when_db_down() {
  export GRAFANA_DB_PASSWORD="x-pw" DOCKER_FAIL=1
  run_reader
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_reader_env
  if "$t"; then
    echo "PASS $t"
  else
    echo "FAIL $t"
    failed=$((failed + 1))
  fi
  teardown_env
done
[ "$failed" -eq 0 ] || { echo "$failed test(s) failed" >&2; exit 1; }
echo "all passed"
