#!/usr/bin/env bash
# Tests for deploy/set-secret.sh. Run: bash tests/deploy/test_set_secret.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

SECRET='s3cr3t-VALUE_abc123'

# run_set <stdin text> <args...>: the secret(s) arrive on stdin, never as arguments.
run_set() {
  local input=$1
  shift
  set +e
  printf '%s' "$input" | bash "$REPO_ROOT/deploy/set-secret.sh" "$@" >"$TMP/out" 2>"$TMP/err"
  RC=$? # used by tests (sourced)
  export RC
  set -e
}

env_file() { echo "$DEPLOY_DIR/.env"; }

test_adds_new_key_and_keeps_mode() {
  chmod 0600 "$(env_file)"
  run_set "$SECRET"$'\n' HOMESERVER_TODOIST_TOKEN
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  grep -qx "HOMESERVER_TODOIST_TOKEN=$SECRET" "$(env_file)" || fail "key not written" || return 1
  [ "$(stat -c %a "$(env_file)")" = 600 ] || fail "mode must stay 0600" || return 1
}

test_never_prints_the_value() {
  run_set "$SECRET"$'\n' HOMESERVER_TODOIST_TOKEN
  ! grep -q "$SECRET" "$TMP/out" "$TMP/err" || fail "secret leaked to output" || return 1
  assert_out_has "HOMESERVER_TODOIST_TOKEN" || return 1
}

test_replaces_existing_key_without_duplicates() {
  printf '# comment\nFOO=1\nHOMESERVER_TODOIST_TOKEN=old\nexport HOMESERVER_TODOIST_TOKEN=older\nBAR=2\n' >"$(env_file)"
  run_set "$SECRET"$'\n' HOMESERVER_TODOIST_TOKEN
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(grep -c 'HOMESERVER_TODOIST_TOKEN' "$(env_file)")" -eq 1 ] || fail "expected exactly one assignment" || return 1
  grep -qx "HOMESERVER_TODOIST_TOKEN=$SECRET" "$(env_file)" || fail "new value missing" || return 1
  grep -qx '# comment' "$(env_file)" && grep -qx 'FOO=1' "$(env_file)" && grep -qx 'BAR=2' "$(env_file)" ||
    fail "other lines must be preserved" || return 1
}

test_commented_example_is_left_alone() {
  printf '# HOMESERVER_TODOIST_TOKEN=\n' >"$(env_file)"
  run_set "$SECRET"$'\n' HOMESERVER_TODOIST_TOKEN
  grep -qx '# HOMESERVER_TODOIST_TOKEN=' "$(env_file)" || fail "comment must be kept" || return 1
  grep -qx "HOMESERVER_TODOIST_TOKEN=$SECRET" "$(env_file)" || fail "value missing" || return 1
}

test_several_keys_read_in_order() {
  run_set $'id-value\nsecret-value\n' HOMESERVER_GOOGLE_CLIENT_ID HOMESERVER_GOOGLE_CLIENT_SECRET
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  grep -qx 'HOMESERVER_GOOGLE_CLIENT_ID=id-value' "$(env_file)" || fail "first key" || return 1
  grep -qx 'HOMESERVER_GOOGLE_CLIENT_SECRET=secret-value' "$(env_file)" || fail "second key" || return 1
}

test_value_with_space_or_hash_is_single_quoted() {
  run_set 'a b#c'$'\n' MY_KEY
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  grep -qx "MY_KEY='a b#c'" "$(env_file)" || fail "value must be single quoted" || return 1
}

test_value_with_single_quote_is_rejected_and_file_unchanged() {
  printf 'FOO=1\n' >"$(env_file)"
  run_set "it's"$'\n' MY_KEY
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  [ "$(cat "$(env_file)")" = 'FOO=1' ] || fail "file must be unchanged" || return 1
}

test_empty_value_is_rejected() {
  printf 'FOO=1\n' >"$(env_file)"
  run_set $'\n' MY_KEY
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  [ "$(cat "$(env_file)")" = 'FOO=1' ] || fail "file must be unchanged" || return 1
}

test_invalid_key_name_is_rejected() {
  run_set "$SECRET"$'\n' 'bad-key'
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  run_set "$SECRET"$'\n' 'A=B'
  [ "$RC" -ne 0 ] || fail "expected non-zero exit for A=B" || return 1
  [ ! -s "$(env_file)" ] || fail "file must be unchanged" || return 1
}

test_missing_env_file_is_an_error() {
  rm -f "$(env_file)"
  run_set "$SECRET"$'\n' MY_KEY
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has ".env" || return 1
}

test_no_arguments_prints_usage() {
  run_set ''
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  assert_err_has "usage" || return 1
}

test_list_shows_names_not_values() {
  printf 'HOMESERVER_TODOIST_TOKEN=%s\nEMPTY_ONE=\n# commented=1\n' "$SECRET" >"$(env_file)"
  run_set '' --list
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_out_has "HOMESERVER_TODOIST_TOKEN" || return 1
  assert_out_has "EMPTY_ONE" || return 1
  ! grep -q "$SECRET" "$TMP/out" "$TMP/err" || fail "value leaked by --list" || return 1
  ! grep -q "commented" "$TMP/out" || fail "comments must not be listed" || return 1
}

test_apply_recreates_stack_without_leaking() {
  run_set "$SECRET"$'\n' --apply HOMESERVER_TODOIST_TOKEN
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_has '^docker compose up -d$' || return 1
  assert_log_lacks "$SECRET" || return 1
}

test_apply_is_the_default() {
  run_set "$SECRET"$'\n' HOMESERVER_TODOIST_TOKEN
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_has '^docker compose up -d$' || return 1
  assert_log_lacks "$SECRET" || return 1
}

test_no_apply_does_not_touch_docker() {
  run_set "$SECRET"$'\n' --no-apply HOMESERVER_TODOIST_TOKEN
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_log_lacks '^docker' || return 1
  assert_out_has "not applied" || return 1
}

test_unset_removes_the_key_and_keeps_everything_else() {
  printf '# comment\n# HOMESERVER_STORYGRAPH_EMAIL=example\nFOO=1\nHOMESERVER_STORYGRAPH_EMAIL=a@b.c\nexport HOMESERVER_STORYGRAPH_PASSWORD=%s\nBAR=2\n' "$SECRET" >"$(env_file)"
  chmod 0600 "$(env_file)"
  run_set "" --unset HOMESERVER_STORYGRAPH_EMAIL HOMESERVER_STORYGRAPH_PASSWORD
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  ! grep -q '^[^#]*HOMESERVER_STORYGRAPH' "$(env_file)" || fail "assignment still present" || return 1
  grep -qx '# HOMESERVER_STORYGRAPH_EMAIL=example' "$(env_file)" || fail "comment must be kept" || return 1
  grep -qx 'FOO=1' "$(env_file)" && grep -qx 'BAR=2' "$(env_file)" && grep -qx '# comment' "$(env_file)" ||
    fail "other lines must be preserved" || return 1
  [ "$(stat -c %a "$(env_file)")" = 600 ] || fail "mode must stay 0600" || return 1
  assert_out_has "removed HOMESERVER_STORYGRAPH_EMAIL" || return 1
  assert_out_has "removed HOMESERVER_STORYGRAPH_PASSWORD" || return 1
  ! grep -q "$SECRET" "$TMP/out" "$TMP/err" || fail "value leaked" || return 1
}

test_unset_of_a_missing_key_is_not_an_error() {
  printf 'FOO=1\n' >"$(env_file)"
  run_set "" --unset HOMESERVER_NOPE
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_out_has "not present: HOMESERVER_NOPE" || return 1
  grep -qx 'FOO=1' "$(env_file)" || fail "file must be unchanged" || return 1
}

test_unset_applies_by_default_and_no_apply_skips_docker() {
  printf 'HOMESERVER_X=1\n' >"$(env_file)"
  run_set "" --unset HOMESERVER_X
  assert_log_has '^docker compose up -d$' || return 1
  printf 'HOMESERVER_X=1\n' >"$(env_file)"
  : >"$LOG" 2>/dev/null || true
  run_set "" --no-apply --unset HOMESERVER_X
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  assert_out_has "not applied" || return 1
}

test_unset_needs_a_key_and_rejects_bad_names() {
  run_set "" --unset
  [ "$RC" -eq 2 ] || fail "no key: expected exit 2, got $RC" || return 1
  run_set "" --unset 'bad name'
  [ "$RC" -eq 2 ] || fail "bad name: expected exit 2, got $RC" || return 1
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
