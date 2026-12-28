#!/usr/bin/env bash
# Tests for deploy/impact-map-build.sh. Run: bash tests/deploy/test_impact_map_build.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
SCRIPT="$REPO_ROOT/deploy/impact-map-build.sh"
FAILS=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; FAILS=$((FAILS + 1)); }

setup() {
  TMP=$(mktemp -d)
  export STATE_DIR="$TMP/state" REPO="$TMP/repo"
  export PY="python3" PYTHONPATH="$REPO_ROOT/src"
  mkdir -p "$REPO/src/homeserver" "$REPO/tests"
  git -C "$REPO" init -q
  git -C "$REPO" config user.email t@example.com
  git -C "$REPO" config user.name t
  echo a >"$REPO/src/homeserver/leaf.py"
  echo b >"$REPO/tests/test_a.py"
  git -C "$REPO" add -A
  git -C "$REPO" commit -qm base
  # fake full run: the test log names the failing test files in $FAIL_TESTS
  export RUN_CMD='printf "%s" "$FAIL_TESTS" >"$WORK/test.log"; : >"$PART_COV"; echo "$BATCH_FILES" >>"$CALLS"'
  export CALLS="$TMP/calls"
  unset BATCH_SIZE BUDGET_SECONDS
  export COVERAGE_CMD='[ -z "${NO_COV:-}" ] && echo "{\"files\": {\"src/homeserver/leaf.py\": {\"contexts\": {\"1\": [\"tests/test_a.py::t|run\"]}}}}" >"$WORK/cov.json"'
  export FAIL_TESTS=""
  unset NO_COV
}

run() { bash "$SCRIPT" >"$TMP/out" 2>&1; }

setup
run && [ -f "$STATE_DIR/map.json" ] && grep -q tests/test_a.py "$STATE_DIR/map.json" && ok "first build writes the map" || bad "first build writes the map"

# a commit touching leaf.py, then a failing test the map did not select
echo c >>"$REPO/src/homeserver/leaf.py"
git -C "$REPO" commit -qam "change leaf"
export FAIL_TESTS=$'FAILED tests/test_a.py::t - x\nFAILED tests/test_other.py::t - y\n'
run
if grep -q '"test": "tests/test_other.py"' "$STATE_DIR/impact-misses.jsonl" && ! grep -q 'test_a.py' "$STATE_DIR/impact-misses.jsonl"; then
  ok "a fabricated miss lands in impact-misses.jsonl"
else
  bad "a fabricated miss lands in impact-misses.jsonl"
fi
tail -1 "$STATE_DIR/impact-runs.jsonl" | grep -q '"caught": 1, "missed": 1' && ok "run record counts hits and misses" || bad "run record counts hits and misses"

# failed rebuild keeps the old map and does not move last-sha
before=$(cat "$STATE_DIR/map.json")
sha_before=$(cat "$STATE_DIR/last-sha")
echo d >>"$REPO/src/homeserver/leaf.py"
git -C "$REPO" commit -qam "again"
export NO_COV=1
if ! run && [ "$(cat "$STATE_DIR/map.json")" = "$before" ] && [ "$(cat "$STATE_DIR/last-sha")" = "$sha_before" ] && [ ! -e "$STATE_DIR/map.json.new" ]; then
  ok "a failed rebuild keeps the old map"
else
  bad "a failed rebuild keeps the old map"
fi

# batched: a spent time budget stops after one batch and the next run resumes where it left off
setup
echo b >"$REPO/tests/test_b.py"
echo b >"$REPO/tests/test_c.py"
git -C "$REPO" add -A
git -C "$REPO" commit -qm more
export BATCH_SIZE=1 BUDGET_SECONDS=1
export RUN_CMD="sleep 1; $RUN_CMD"
if run && [ ! -e "$STATE_DIR/map.json" ] && grep -q '1 of 3 batches' "$TMP/out"; then
  ok "a partial build publishes no map"
else
  bad "a partial build publishes no map"
fi
run
run
if [ -f "$STATE_DIR/map.json" ] && [ "$(tr '\n' ' ' <"$CALLS")" = "tests/test_a.py tests/test_b.py tests/test_c.py " ]; then
  ok "later runs resume and the last one writes the map"
else
  bad "later runs resume and the last one writes the map"
fi
[ ! -d "$STATE_DIR/parts" ] && ok "parts are removed once the map is written" || bad "parts are removed once the map is written"

# parts made at another commit are thrown away
run # one batch of a new cycle
echo e >>"$REPO/src/homeserver/leaf.py"
git -C "$REPO" commit -qam moved
: >"$CALLS"
run
[ "$(cat "$CALLS")" = "tests/test_a.py" ] && ok "a new commit restarts the cycle" || bad "a new commit restarts the cycle"

# a batch that leaves no coverage is not counted as done
setup
export RUN_CMD='printf "" >"$WORK/test.log"'
if ! run && [ ! -e "$STATE_DIR/map.json" ] && ! ls "$STATE_DIR"/parts/log.* >/dev/null 2>&1; then
  ok "a crashed batch is retried next time"
else
  bad "a crashed batch is retried next time"
fi

[ "$FAILS" -eq 0 ] || { echo "$FAILS failed"; exit 1; }
echo "all passed"
