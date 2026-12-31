#!/usr/bin/env bash
# Tests for deploy/deploy.sh. Run: bash tests/deploy/test_deploy.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

NEW=abc1234def

test_success_deploys_sha() {
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_has "^git checkout --detach $NEW$" || return 1
  assert_log_has '^docker compose up -d --build --remove-orphans --wait --wait-timeout 300$' || return 1
  assert_out_has "deployed $NEW" || return 1
  # checkout precedes compose up
  local co up
  co=$(grep -n "^git checkout --detach $NEW$" "$LOG" | head -1 | cut -d: -f1)
  up=$(grep -n '^docker compose up' "$LOG" | head -1 | cut -d: -f1)
  [ "$co" -lt "$up" ] || fail "checkout must precede compose up" || return 1
}

test_health_failure_rolls_back() {
  export HEALTH_BODY='{"status":"ok","db":"down"}'
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_log_has "^git checkout --detach $PREV_SHA$" || return 1
  [ "$(grep -c '^docker compose up' "$LOG")" -eq 2 ] || fail "expected two compose up calls" || return 1
}

test_rollback_succeeds_when_previous_is_healthy() {
  export HEALTH_UP_ONLY_FOR="$PREV_SHA"
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "failed deploy must still exit non-zero" || return 1
  assert_out_has "rolled back to $PREV_SHA" || return 1
}

test_rollback_failure_is_reported() {
  export HEALTH_BODY='{"status":"ok","db":"down"}'
  export UP_FAIL_ON="2"
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has "ROLLBACK FAILED" || return 1
}

test_side_service_that_stays_down_rolls_back_with_the_hub_up() {
  # the full stack fails for the new commit (call 1) and again for the previous one (call 8)
  export UP_FAIL_ON="1 8" SERVICE_FAIL="gluetun"
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "a side service that stays down must fail the deploy" || return 1
  assert_log_has '^docker compose up -d --build --wait --wait-timeout 300 app$' || return 1
  assert_log_has '^docker compose up -d --wait --wait-timeout 60 caddy$' || return 1
  assert_log_has "^git checkout --detach $PREV_SHA$" || return 1
  assert_err_has "not started: gluetun$" || return 1
  assert_out_has "rolled back to $PREV_SHA" || return 1
  ! grep -q "ROLLBACK FAILED" "$TMP/err" || fail "the hub is up, the rollback did not fail" || return 1
}

test_side_service_that_starts_on_retry_deploys() {
  export UP_FAIL_ON="1" SERVICE_FAIL_ONCE="gluetun"
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_out_has "deployed $NEW" || return 1
  assert_log_lacks "^git checkout --detach $PREV_SHA$" || return 1
}

test_app_failing_to_start_rolls_back() {
  export UP_FAIL_ON="1 2"
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_log_has "^git checkout --detach $PREV_SHA$" || return 1
}

test_no_previous_commit_fails_clearly() {
  export PREV_SHA=""
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has "no previous commit" || return 1
  assert_log_lacks '^git checkout' || return 1
  assert_log_lacks '^docker compose up' || return 1
}

test_env_and_volume_untouched() {
  echo "POSTGRES_PASSWORD=secret" >"$DEPLOY_DIR/.env"
  local before
  before=$(cksum <"$DEPLOY_DIR/.env")
  export HEALTH_BODY=''
  run_deploy "$NEW"
  assert_log_lacks 'down' || return 1
  assert_log_lacks ' -v' || return 1
  assert_log_lacks 'volume' || return 1
  [ "$before" = "$(cksum <"$DEPLOY_DIR/.env")" ] || fail ".env was modified" || return 1
}

test_port_read_from_env_file() {
  printf 'HOMESERVER_PORT=9123\nOTHER=x\n' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0" || return 1
  assert_log_has 'curl .*http://127\.0\.0\.1:9123/health' || return 1
}

test_health_url_uses_host_and_port_from_env_file() {
  printf '# comment\nHOMESERVER_HOST="192.168.1.10"\nHOMESERVER_PORT=8080\n' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0" || return 1
  assert_log_has 'curl .*http://192\.168\.1\.10:8080/health' || return 1
}

test_health_url_defaults_without_env_file_keys() {
  printf 'POSTGRES_USER=x\n#HOMESERVER_PORT=1111\n' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  assert_log_has 'curl .*http://127\.0\.0\.1:8000/health' || return 1
}

test_health_url_zero_host_checks_loopback() {
  printf 'HOMESERVER_HOST=0.0.0.0\nHOMESERVER_PORT=8080\n' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  assert_log_has 'curl .*http://127\.0\.0\.1:8080/health' || return 1
}

test_explicit_health_url_wins() {
  printf 'HOMESERVER_HOST=192.168.1.10\nHOMESERVER_PORT=8080\n' >"$DEPLOY_DIR/.env"
  export HEALTH_URL="http://example.test:9/h"
  run_deploy "$NEW"
  assert_log_has 'curl .*http://example\.test:9/h' || return 1
  assert_log_lacks '192\.168' || return 1
}

test_env_contents_not_printed() {
  printf 'POSTGRES_PASSWORD=s3cr3t-pw\nHOMESERVER_PORT=8080\n' >"$DEPLOY_DIR/.env"
  export HEALTH_BODY=''
  run_deploy "$NEW"
  ! grep -q 's3cr3t-pw' "$TMP/out" "$TMP/err" || fail "secret printed" || return 1
}

test_curl_has_timeouts_and_is_bounded() {
  export HEALTH_BODY=''
  export HEALTH_RETRIES=4
  run_deploy "$NEW"
  assert_log_has 'curl .*--connect-timeout' || return 1
  assert_log_has 'curl .*--max-time' || return 1
  # first attempt (new sha) polls exactly HEALTH_RETRIES times, rollback another HEALTH_RETRIES
  [ "$(grep -c '^curl' "$LOG")" -eq 8 ] || fail "expected 8 curl calls" || return 1
}

test_env_inline_comment_stripped() {
  printf 'HOMESERVER_HOST=192.168.1.50 # LAN\nHOMESERVER_PORT=8080\t# web\n' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0" || return 1
  assert_log_has 'curl .*http://192\.168\.1\.50:8080/health$' || return 1
}

test_env_export_prefix_supported() {
  printf 'export HOMESERVER_PORT=8080\n  export   HOMESERVER_HOST=10.1.2.3\n' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0" || return 1
  assert_log_has 'curl .*http://10\.1\.2\.3:8080/health$' || return 1
}

test_env_quoted_value_keeps_hash() {
  printf 'HOMESERVER_HOST="host#1" # c\nHOMESERVER_PORT='"'"'81#2'"'"'\nHOMESERVER_PORT=8080\n' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  assert_log_has 'curl .*http://host#1:8080/health$' || return 1
  printf 'HOMESERVER_PORT='"'"'81#2'"'"'\n' >"$DEPLOY_DIR/.env"
  : >"$LOG"
  run_deploy "$NEW"
  assert_log_has 'curl .*http://127\.0\.0\.1:81#2/health$' || return 1
}

test_prune_called_after_successful_deploy() {
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0" || return 1
  assert_log_has '^docker image prune -f$' || return 1
  local up pr
  up=$(grep -n '^docker compose up' "$LOG" | head -1 | cut -d: -f1)
  pr=$(grep -n '^docker image prune' "$LOG" | head -1 | cut -d: -f1)
  [ "$up" -lt "$pr" ] || fail "prune must follow compose up" || return 1
}

test_prune_not_called_when_deploy_fails() {
  export HEALTH_BODY=''
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_log_lacks 'image prune' || return 1
}

test_prune_failure_does_not_fail_deploy() {
  export PRUNE_FAIL=1
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_out_has "deployed $NEW" || return 1
  assert_err_has "image prune failed" || return 1
}

test_builder_prune_runs_with_default_cap_after_deploy() {
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0" || return 1
  assert_log_has '^docker builder prune -f --all --filter until=48h$' || return 1
  assert_out_has 'pruned build cache: 2500000000 bytes' || return 1
  local up bp
  up=$(grep -n '^docker compose up' "$LOG" | head -1 | cut -d: -f1)
  bp=$(grep -n '^docker builder prune' "$LOG" | head -1 | cut -d: -f1)
  [ "$up" -lt "$bp" ] || fail "builder prune must follow compose up" || return 1
}

test_builder_prune_cap_read_from_env_file() {
  echo 'BUILD_CACHE_CAP_GB=4' >"$DEPLOY_DIR/.env"
  export BUILD_CACHE_TOTAL=5GB
  run_deploy "$NEW"
  assert_log_has '^docker builder prune -f --all --filter until=48h$' || return 1
}

test_builder_prune_skipped_when_cache_is_under_the_cap() {
  export BUILD_CACHE_TOTAL=8.219GB
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0" || return 1
  assert_log_lacks 'builder prune' || return 1
  assert_out_has 'build cache under cap' || return 1
}

test_builder_prune_cap_zero_skips() {
  echo 'BUILD_CACHE_CAP_GB=0' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0" || return 1
  assert_log_lacks 'builder prune' || return 1
}

test_builder_prune_junk_cap_falls_back_to_default() {
  echo 'BUILD_CACHE_CAP_GB=lots' >"$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  assert_log_has '^docker builder prune -f --all --filter until=48h$' || return 1
}

test_builder_prune_failure_does_not_fail_or_roll_back() {
  export BUILDER_PRUNE_FAIL=1
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_out_has "deployed $NEW" || return 1
  assert_err_has "builder prune failed" || return 1
  assert_log_lacks "^git checkout --detach $PREV_SHA$" || return 1
}

test_builder_prune_not_called_when_deploy_fails() {
  export HEALTH_BODY=''
  run_deploy "$NEW"
  assert_log_lacks 'builder prune' || return 1
}

test_git_unreadable_mentions_runner_user() {
  export GIT_BROKEN=1
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "dubious ownership" || return 1
  assert_err_has "sudo -u homeserver-runner" || return 1
  ! grep -q "no previous commit" "$TMP/err" || fail "misleading message" || return 1
  assert_log_lacks '^git checkout' || return 1
}

test_rejects_option_like_sha() {
  local bad
  for bad in --force -x; do
    : >"$LOG"
    run_deploy "$bad"
    [ "$RC" -eq 2 ] || fail "$bad: expected exit 2, got $RC" || return 1
    assert_err_has "invalid sha" || return 1
    [ ! -s "$LOG" ] || fail "$bad: git/docker was called" || return 1
  done
}

test_rejects_branch_name_sha() {
  local bad
  for bad in master origin/master HEAD; do
    : >"$LOG"
    run_deploy "$bad"
    [ "$RC" -eq 2 ] || fail "$bad: expected exit 2, got $RC" || return 1
    assert_err_has "invalid sha" || return 1
    [ ! -s "$LOG" ] || fail "$bad: git/docker was called" || return 1
  done
}

test_unknown_sha_fails_without_compose() {
  export VERIFY_FAIL=1
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_log_lacks '^git checkout' || return 1
  assert_log_lacks '^docker compose up' || return 1
  assert_err_has "not found" || return 1
}

test_commit_not_on_master_is_refused() {
  export NOT_ON_MASTER=1
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has "not on origin/master" || return 1
  assert_log_lacks '^git checkout' || return 1
  assert_log_lacks '^docker compose up' || return 1
}

test_older_commit_is_skipped_without_failing() {
  export OLDER_THAN_DEPLOYED=1
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_out_has "older than the deployed commit" || return 1
  assert_log_lacks '^git checkout' || return 1
  assert_log_lacks '^docker compose up' || return 1
}

test_redeploying_the_current_commit_still_runs() {
  export OLDER_THAN_DEPLOYED=1 PREV_SHA=feed1234
  run_deploy "$PREV_SHA"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_has '^docker compose up' || return 1
}

test_missing_sha_is_usage_error() {
  run_deploy
  [ "$RC" -eq 2 ] || fail "expected exit 2, got $RC" || return 1
  assert_log_lacks '^git' || return 1
}

test_concurrent_deploy_is_refused_without_touching_state() {
  exec 8>"$DEPLOY_DIR/.deploy.lock"
  flock -n 8 || fail "could not take test lock" || return 1
  run_deploy "$NEW"
  exec 8>&-
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has "another deploy is running" || return 1
  [ ! -s "$LOG" ] || fail "git/docker was called" || return 1
}

test_lock_is_released_after_deploy() {
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "first run: expected exit 0" || return 1
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "second run: expected exit 0" || return 1
}

test_missing_env_aborts_before_checkout() {
  rm -f "$DEPLOY_DIR/.env"
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has ".env" || return 1
  assert_log_lacks '^git checkout' || return 1
  assert_log_lacks '^docker compose up' || return 1
}

test_invalid_compose_aborts_before_checkout() {
  export COMPOSE_CONFIG_FAIL=1
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has "docker compose config" || return 1
  assert_log_lacks '^git checkout' || return 1
  assert_log_lacks '^docker compose up' || return 1
}

test_valid_compose_is_checked_quietly() {
  run_deploy "$NEW"
  assert_log_has '^docker compose config -q$' || return 1
}

test_backup_runs_before_compose_up() {
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_has '^backup-stub$' || return 1
  local bk co up
  bk=$(grep -n '^backup-stub$' "$LOG" | head -1 | cut -d: -f1)
  co=$(grep -n "^git checkout --detach $NEW$" "$LOG" | head -1 | cut -d: -f1)
  up=$(grep -n '^docker compose up' "$LOG" | head -1 | cut -d: -f1)
  [ "$bk" -lt "$co" ] && [ "$bk" -lt "$up" ] || fail "backup must precede checkout and compose up" || return 1
}

test_backup_failure_aborts_deploy() {
  export BACKUP_FAIL=1
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has "backup failed" || return 1
  assert_log_lacks '^git checkout' || return 1
  assert_log_lacks '^docker compose up' || return 1
}

test_first_deploy_skips_backup() {
  export FRESH_INSTALL=1 BACKUP_FAIL=1 # a backup attempt would fail, so skipping is what lets this pass
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_lacks '^backup-stub$' || return 1
  assert_err_has "first deploy" || return 1
  assert_out_has "deployed $NEW" || return 1
}

test_existing_volume_without_containers_is_still_backed_up() {
  export NO_CONTAINERS=1 BACKUP_FAIL=1
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_log_has '^backup-stub$' || return 1
  assert_log_lacks '^git checkout' || return 1
}

test_backup_skipped_for_older_commit() {
  export OLDER_THAN_DEPLOYED=1
  run_deploy "$NEW"
  assert_log_lacks '^backup-stub$' || return 1
}

test_no_pull_by_default() {
  run_deploy "$NEW"
  assert_log_lacks 'compose build' || return 1
}

test_deploy_pull_flag_builds_with_pull_before_up() {
  export DEPLOY_PULL=1
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_has '^docker compose build --pull$' || return 1
  local b up
  b=$(grep -n '^docker compose build --pull' "$LOG" | head -1 | cut -d: -f1)
  up=$(grep -n '^docker compose up' "$LOG" | head -1 | cut -d: -f1)
  [ "$b" -lt "$up" ] || fail "pull build must precede compose up" || return 1
}

test_pull_failure_rolls_back() {
  export DEPLOY_PULL=1 BUILD_FAIL=1
  run_deploy "$NEW"
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_log_has "^git checkout --detach $PREV_SHA$" || return 1
}

test_grafana_view_is_refreshed_after_a_healthy_deploy() {
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_has 'compose exec -T db sh -c .*ON_ERROR_STOP' || return 1
  grep -q "CREATE OR REPLACE VIEW grafana_records" "$TMP/view.sql" || fail "view sql not piped to psql" || return 1
  local up ex
  up=$(grep -n '^docker compose up' "$LOG" | head -1 | cut -d: -f1)
  ex=$(grep -n 'ON_ERROR_STOP' "$LOG" | head -1 | cut -d: -f1)
  [ "$up" -lt "$ex" ] || fail "the view must be refreshed after compose up" || return 1
}

test_grafana_view_is_skipped_when_it_does_not_exist() {
  export VIEW_ABSENT=1
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_lacks 'ON_ERROR_STOP' || return 1
}

test_grafana_view_failure_only_warns() {
  export VIEW_APPLY_FAIL=1
  run_deploy "$NEW"
  [ "$RC" -eq 0 ] || fail "a view failure must not fail a healthy deploy" || return 1
  assert_out_has "deployed $NEW" || return 1
  assert_err_has "grafana view" || return 1
  assert_log_lacks "^git checkout --detach $PREV_SHA$" || return 1
}

test_grafana_view_not_touched_when_deploy_fails() {
  export HEALTH_BODY='{"status":"ok","db":"down"}'
  run_deploy "$NEW"
  assert_log_lacks 'ON_ERROR_STOP' || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_env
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
