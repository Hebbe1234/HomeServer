#!/usr/bin/env bash
# Tests for deploy/claude-usage-sync.sh. Run: bash tests/deploy/test_claude_usage_sync.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

setup_sync() {
  setup_env
  SRC="$TMP/src"
  DST="$TMP/dst"
  mkdir -p "$SRC/-home-x/sub" "$DST"
  printf '{"a":1}\n' >"$SRC/-home-x/s1.jsonl"
  printf '{"b":2}\n' >"$SRC/-home-x/sub/s2.jsonl"
  printf 'secret' >"$SRC/-home-x/notes.txt"
  chmod 600 "$SRC"/-home-x/s1.jsonl "$SRC"/-home-x/sub/s2.jsonl
  chmod 700 "$SRC/-home-x"
  export CLAUDE_USAGE_SRC="$SRC" CLAUDE_USAGE_DEST="$DST" CLAUDE_USAGE_OWNER="$(id -u):$(id -g)"
}

run_sync() {
  set +e
  bash "$REPO_ROOT/deploy/claude-usage-sync.sh" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  export RC
  set -e
}

test_copies_only_jsonl_and_keeps_them_private() {
  setup_sync
  run_sync
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ -f "$DST/-home-x/s1.jsonl" ] && [ -f "$DST/-home-x/sub/s2.jsonl" ] || fail "transcripts not copied" || return 1
  [ ! -e "$DST/-home-x/notes.txt" ] || fail "non-transcript file copied" || return 1
  [ "$(stat -c %a "$DST/-home-x/s1.jsonl")" = 600 ] || fail "file mode should be 600" || return 1
  [ "$(stat -c %a "$DST/-home-x")" = 700 ] || fail "dir mode should be 700" || return 1
}

test_copy_is_chowned_to_the_app_uid() {
  setup_sync
  run_sync
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(stat -c %u:%g "$DST/-home-x/s1.jsonl")" = "$CLAUDE_USAGE_OWNER" ] || fail "wrong owner" || return 1
}

test_removed_transcripts_disappear_from_the_copy() {
  setup_sync
  run_sync
  rm "$SRC/-home-x/s1.jsonl"
  run_sync
  [ ! -e "$DST/-home-x/s1.jsonl" ] || fail "deleted source still copied" || return 1
}

test_missing_source_directory_fails_without_deleting_the_copy() {
  setup_sync
  run_sync
  rm -rf "$SRC"
  run_sync
  [ "$RC" -ne 0 ] || fail "expected a non-zero exit" || return 1
  [ -f "$DST/-home-x/s1.jsonl" ] || fail "copy must survive a missing source" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  if "$t"; then echo "PASS $t"; else echo "FAIL $t"; failed=$((failed + 1)); fi
  teardown_env
done
[ "$failed" -eq 0 ] || { echo "$failed test(s) failed" >&2; exit 1; }
echo "all passed"
