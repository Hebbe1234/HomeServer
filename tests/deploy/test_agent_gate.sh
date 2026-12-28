#!/usr/bin/env bash
# Tests for deploy/agent-gate.sh. Run: bash tests/deploy/test_agent_gate.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

setup_gate_env() {
  TMP=$(mktemp -d)
  export LOG="$TMP/calls.log"
  : >"$LOG"
  export PROC_DIR="$TMP/proc" DEPLOY_LOCK="$TMP/deploy.lock" AGENT_LOG_DIR="$TMP/logs"
  export PGREP="$TMP/pgrep" CLAUDE_COUNT=0
  unset AGENT_GATE_LIGHT AGENT_GATE_ALWAYS AGENT_GATE_BUDGET_URL
  export CURL="$TMP/curl" CURL_BODY='' CURL_RC=0
  # shellcheck disable=SC2016 # expanded when the stub runs
  printf '#!/usr/bin/env bash\necho "$*" >>"$LOG"\nprintf "%%s" "$CURL_BODY"\nexit "$CURL_RC"\n' >"$CURL"
  chmod +x "$CURL"
  mkdir -p "$PROC_DIR/pressure"
  : >"$DEPLOY_LOCK"
  # shellcheck disable=SC2016 # expanded when the stub runs
  printf '#!/usr/bin/env bash\necho "$CLAUDE_COUNT"\n[ "$CLAUDE_COUNT" -gt 0 ]\n' >"$PGREP"
  chmod +x "$PGREP"
  set_psi 0.50
  set_mem 2000000 4000000 4000000
}

# set_psi AVG60
set_psi() {
  printf 'some avg10=0.00 avg60=%s avg300=0.00 total=1\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=1\n' "$1" >"$PROC_DIR/pressure/memory"
}

# set_mem AVAILABLE_KB SWAPTOTAL_KB SWAPFREE_KB
set_mem() {
  printf 'MemTotal:        8000000 kB\nMemAvailable:    %s kB\nSwapTotal:       %s kB\nSwapFree:        %s kB\n' "$1" "$2" "$3" >"$PROC_DIR/meminfo"
}

run_gate() {
  set +e
  bash "$REPO_ROOT/deploy/agent-gate.sh" "$@" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  export RC
  set -e
}

skip_lines() { cat "$AGENT_LOG_DIR/gate-skips.log" 2>/dev/null | wc -l; }

test_healthy_is_green_and_logs_nothing() {
  run_gate autopilot
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  grep -q '^green ' "$TMP/out" || fail "not green" || return 1
  [ "$(skip_lines)" -eq 0 ] || fail "logged on green" || return 1
}

test_heavy_pressure_is_red() {
  set_psi 40.00
  run_gate autopilot
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  grep -q '^red .*pressure' "$TMP/out" || fail "not red/pressure" || return 1
  [ "$(skip_lines)" -eq 1 ] || fail "expected one log line" || return 1
  grep -qE '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]+.* skip autopilot red .*pressure' "$AGENT_LOG_DIR/gate-skips.log" || fail "log format" || return 1
}

test_swap_and_low_available_is_red() {
  set_mem 200000 4000000 200000
  run_gate autopilot
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  grep -q '^red .*swap' "$TMP/out" || fail "not red/swap" || return 1
}

test_full_swap_with_plenty_available_is_green_by_default() {
  # Swap fills with cold pages and stays full; only memory pressure and low available RAM count.
  set_mem 3000000 4000000 40000
  run_gate autopilot
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  grep -q '^green' "$TMP/out" || fail "not green" || return 1
}

test_high_swap_with_plenty_available_is_only_amber() {
  export GATE_SWAP_AMBER=70
  set_mem 2000000 4000000 600000
  run_gate janitor
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  grep -q '^green (amber: light job allowed)' "$TMP/out" || fail "not light-green" || return 1
}

test_held_lock_is_red() {
  flock -n "$DEPLOY_LOCK" sleep 5 &
  local pid=$!
  sleep 0.3
  run_gate janitor
  kill "$pid" 2>/dev/null || true
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  grep -q '^red .*deploy' "$TMP/out" || fail "not red/deploy" || return 1
  [ "$(skip_lines)" -eq 1 ] || fail "expected one log line" || return 1
}

test_free_lock_file_is_not_held() {
  run_gate autopilot
  grep -q '^green' "$TMP/out" || fail "not green" || return 1
}

test_two_claude_processes_is_amber_heavy_skips() {
  export CLAUDE_COUNT=2
  run_gate autopilot
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  grep -q '^amber ' "$TMP/out" || fail "not amber" || return 1
  grep -q ' skip autopilot amber ' "$AGENT_LOG_DIR/gate-skips.log" || fail "log" || return 1
  [ "$(skip_lines)" -eq 1 ] || fail "expected one log line" || return 1
}

test_two_claude_processes_light_agents_run() {
  export CLAUDE_COUNT=2
  local a
  for a in janitor merger; do
    run_gate "$a"
    [ "$RC" -eq 0 ] || fail "$a rc $RC" || return 1
    grep -q '^green (amber: light job allowed)' "$TMP/out" || fail "$a not light-green" || return 1
  done
  [ "$(skip_lines)" -eq 0 ] || fail "light run logged" || return 1
}

test_custom_light_list() {
  export CLAUDE_COUNT=2 AGENT_GATE_LIGHT="ideas"
  run_gate ideas
  [ "$RC" -eq 0 ] || fail "ideas rc $RC" || return 1
  run_gate janitor
  [ "$RC" -eq 1 ] || fail "janitor rc $RC" || return 1
}

test_always_turns_red_into_green() {
  set_psi 40.00
  export AGENT_GATE_ALWAYS="janitor merger"
  run_gate merger
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  grep -q '^green' "$TMP/out" || fail "not green" || return 1
  run_gate autopilot
  [ "$RC" -eq 1 ] || fail "autopilot rc $RC" || return 1
}

test_missing_psi_degrades_to_meminfo() {
  rm -rf "$PROC_DIR/pressure"
  run_gate autopilot
  [ "$RC" -eq 0 ] || fail "healthy rc $RC" || return 1
  grep -q '^green' "$TMP/out" || fail "not green" || return 1
  set_mem 200000 4000000 200000
  run_gate autopilot
  [ "$RC" -eq 1 ] || fail "swap rc $RC" || return 1
}

test_thresholds_from_env() {
  set_psi 12.00
  export GATE_PSI_RED=10
  run_gate autopilot
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  grep -q '^red' "$TMP/out" || fail "not red" || return 1
}

test_requires_agent_name() {
  run_gate
  [ "$RC" -eq 2 ] || fail "rc $RC" || return 1
}

test_budget_url_unset_never_calls_curl() {
  export CURL_BODY='{"verdict":"red","reason":"x"}'
  run_gate autopilot
  [ "$RC" -eq 0 ] || fail "rc $RC" || return 1
  [ ! -s "$LOG" ] || fail "curl was called" || return 1
}

test_budget_red_blocks_and_logs_reason() {
  export AGENT_GATE_BUDGET_URL=http://hub/agent-gate/budget
  export CURL_BODY='{"verdict":"red","reason":"5-hour token budget used 120% (limit reached)","five_hour_tokens":1,"week_tokens":2}'
  run_gate autopilot
  [ "$RC" -eq 1 ] || fail "rc $RC" || return 1
  grep -q '^red .*5-hour token budget' "$TMP/out" || fail "not red/budget" || return 1
  grep -q -- '--max-time 2 http://hub/agent-gate/budget' "$LOG" || fail "curl args" || return 1
  grep -q ' skip autopilot red .*budget' "$AGENT_LOG_DIR/gate-skips.log" || fail "log" || return 1
}

test_budget_amber_skips_heavy_but_not_light() {
  export AGENT_GATE_BUDGET_URL=http://hub/b
  export CURL_BODY='{"verdict":"amber","reason":"7-day token budget used 85%"}'
  run_gate autopilot
  [ "$RC" -eq 1 ] || fail "heavy rc $RC" || return 1
  grep -q '^amber .*budget' "$TMP/out" || fail "not amber" || return 1
  run_gate janitor
  [ "$RC" -eq 0 ] || fail "light rc $RC" || return 1
}

test_budget_worse_of_two_wins() {
  export AGENT_GATE_BUDGET_URL=http://hub/b
  export CURL_BODY='{"verdict":"amber","reason":"7-day token budget used 85%"}'
  set_psi 40.00
  run_gate autopilot
  grep -q '^red .*pressure' "$TMP/out" || fail "not red" || return 1
}

test_budget_green_and_failures_do_not_block() {
  export AGENT_GATE_BUDGET_URL=http://hub/b
  export CURL_BODY='{"verdict":"green","reason":"budget check off"}'
  run_gate autopilot
  [ "$RC" -eq 0 ] || fail "green rc $RC" || return 1
  export CURL_BODY='not json at all' 
  run_gate autopilot
  [ "$RC" -eq 0 ] || fail "bad json rc $RC" || return 1
  export CURL_BODY='' CURL_RC=7
  run_gate autopilot
  [ "$RC" -eq 0 ] || fail "hub down rc $RC" || return 1
  export CURL_BODY='{"verdict":"purple","reason":"?"}' CURL_RC=0
  run_gate autopilot
  [ "$RC" -eq 0 ] || fail "unknown verdict rc $RC" || return 1
  [ "$(skip_lines)" -eq 0 ] || fail "logged" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_gate_env
  if "$t"; then
    echo "PASS $t"
  else
    echo "FAIL $t"
    failed=$((failed + 1))
  fi
  unset GATE_PSI_RED
  teardown_env
done
[ "$failed" -eq 0 ] || { echo "$failed test(s) failed" >&2; exit 1; }
echo "all passed"
