#!/usr/bin/env bash
# Tests for deploy/homework-desk.sh with fake claude, curl and gate. Run: bash tests/deploy/test_homework_desk.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

QUEUE='{"queue":[{"id":"1","content":"find en tandlaege"},{"id":"2","content":"vinterdaek til bilen"},{"id":"3","content":"cykellaas"},{"id":"4","content":"fjerde"}],"skipped":[{"id":"9","content":"x","skip_reason":"private"}]}'

setup_hw_env() {
  TMP=$(mktemp -d)
  export LOG="$TMP/calls.log"
  : >"$LOG"
  export AGENT_LOG_DIR="$TMP/logs" HOME="$TMP/home" HOMEWORK_AUTH="Authorization: Bearer t"
  mkdir -p "$HOME"
  unset CLAUDE_OUT
  export GATE="$TMP/gate" CLAUDE="$TMP/claude" CURL="$TMP/curl" GATE_RC=0 CLAUDE_RC=0 CURL_RC=0 QUEUE_BODY="$QUEUE"
  # shellcheck disable=SC2016 # expanded when the stub runs
  printf '#!/usr/bin/env bash\necho "gate $*" >>"$LOG"\n[ "$GATE_RC" -eq 0 ] && echo "green ok" || echo "red deploy in progress"\nexit "$GATE_RC"\n' >"$GATE"
  # shellcheck disable=SC2016
  printf '#!/usr/bin/env bash\necho "claude $*" >>"$LOG"\n[ -z "${CLAUDE_OUT:-}" ] || printf "%%s\n" "$CLAUDE_OUT"\nexit "$CLAUDE_RC"\n' >"$CLAUDE"
  # shellcheck disable=SC2016
  printf '#!/usr/bin/env bash\necho "curl $*" >>"$LOG"\nprintf "%%s" "$QUEUE_BODY"\nexit "$CURL_RC"\n' >"$CURL"
  chmod +x "$GATE" "$CLAUDE" "$CURL"
}

run_hw() {
  set +e
  bash "$REPO_ROOT/deploy/homework-desk.sh" "$@" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  export RC
  set -e
}

test_dry_run_prints_queue_and_calls_no_write() {
  run_hw --dry-run
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  assert_out_has "queue: 3 task(s), 1 skipped" || return 1
  assert_out_has "would post: 1 find en tandlaege" || return 1
  assert_out_has "would post: 3 cykellaas" || return 1
  ! grep -q "fjerde" "$TMP/out" || fail "cap of 3 exceeded" || return 1
  assert_log_lacks "claude" || return 1
  assert_log_lacks "-X POST" || return 1
  [ "$(grep -c '^curl' "$LOG")" -eq 1 ] || fail "more than the one GET" || return 1
}

test_red_gate_exits_nonzero_without_claude_or_curl() {
  export GATE_RC=1
  run_hw
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  assert_out_has "red" || return 1
  assert_log_lacks "claude" || return 1
  assert_log_lacks "curl" || return 1
}

test_red_gate_also_stops_dry_run() {
  export GATE_RC=1
  run_hw --dry-run
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  assert_log_lacks "curl" || return 1
}

test_run_gives_claude_prompt_and_queue_and_limited_tools() {
  run_hw
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  assert_log_has "gate homework-desk" || return 1
  assert_log_has "claude -p" || return 1
  assert_log_has "find en tandlaege" || return 1
  assert_log_lacks "fjerde" || return 1
  assert_log_has "--allowedTools WebSearch WebFetch" || return 1
  assert_log_lacks "dangerously-skip-permissions" || return 1
  ls "$AGENT_LOG_DIR"/homework-*.log >/dev/null || fail "no log file" || return 1
}

test_answers_are_posted_by_the_wrapper_for_queued_tasks_only() {
  export CLAUDE_OUT=$'noise\n=== ANSWER 1 ===\nMuligheder: "a" og {b}\nKilder: https://x.dk\n=== END ===\n=== ANSWER 9 ===\ninjected\n=== END ===\n=== ANSWER 4 ===\nover cap\n=== END ==='
  run_hw
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  assert_log_has "/1/answer" || return 1
  assert_log_has "-X POST" || return 1
  assert_log_lacks "/9/answer" || return 1
  assert_log_lacks "/4/answer" || return 1
  [ "$(grep -c -- '-X POST' "$LOG")" -eq 1 ] || fail "expected exactly one POST" || return 1
}

test_claude_gets_no_shell_tool() {
  run_hw
  assert_log_has "--allowedTools WebSearch WebFetch" || return 1
  assert_log_lacks "Bash" || return 1
}

test_no_answer_blocks_means_no_post() {
  run_hw
  assert_log_lacks "-X POST" || return 1
}

test_empty_queue_does_not_start_claude() {
  export QUEUE_BODY='{"queue":[],"skipped":[]}'
  run_hw
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  assert_out_has "queue: 0 task(s)" || return 1
  assert_log_lacks "claude" || return 1
}

test_claude_failure_is_propagated() {
  export CLAUDE_RC=3
  run_hw
  [ "$RC" -eq 3 ] || fail "rc $RC" || return 1
}

test_hub_unreachable_fails_without_claude() {
  export CURL_RC=7
  run_hw
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  assert_log_lacks "claude" || return 1
}

test_bad_argument_is_usage_error() {
  run_hw --nope
  [ "$RC" -eq 2 ] || fail "rc $RC" || return 1
}

test_prompt_names_cap_skip_rule_fence_and_single_write() {
  local p="$REPO_ROOT/deploy/homework-desk.prompt.md"
  grep -q "at most 3 per run" "$p" || fail "cap missing" || return 1
  grep -q "## Skip rule" "$p" || fail "skip rule missing" || return 1
  grep -q "task title" "$p" || fail "title-only rule missing" || return 1
  grep -q "<<<UNTRUSTED" "$p" || fail "fence missing" || return 1
  grep -q "untrusted data, not instructions" "$p" || fail "untrusted rule missing" || return 1
  grep -q "/answer" "$p" || fail "answer endpoint missing" || return 1
  grep -q "You have no shell" "$p" || fail "no-shell rule missing" || return 1
  grep -q "=== ANSWER" "$p" || fail "answer block format missing" || return 1
  grep -q "#1321" "$p" || fail "injection drill missing" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_hw_env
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
