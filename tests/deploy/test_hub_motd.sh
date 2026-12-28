#!/usr/bin/env bash
# Tests for deploy/hub-motd.sh and deploy/install-hub-motd.sh. Run: bash tests/deploy/test_hub_motd.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

# Fake `hub` on PATH. MODE: ok | slow | fail | noisy.
make_hub() {
  cat >"$TMP/bin/hub" <<'STUB'
#!/usr/bin/env bash
case "${HUB_MODE:-ok}" in
  slow) exec /bin/sleep 10 ;;
  fail) echo "hub: unreachable" >&2; exit 4 ;;
  noisy) for i in $(seq 1 50); do echo "line $i"; done; exit 0 ;;
esac
case "$1" in
  health) printf 'Server: ok\n  [warn] backup: 2 days old\n' ;;
  brief) printf 'Sunny day, two meetings.\n' ;;
esac
STUB
  chmod +x "$TMP/bin/hub"
}

run_motd() {
  set +e
  bash "$REPO_ROOT/deploy/hub-motd.sh" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  export RC
  set -e
}

test_prints_health_and_brief() {
  make_hub
  run_motd
  [ "$RC" -eq 0 ] || fail "exit $RC" || return 1
  assert_out_has "Server: ok" || return 1
  assert_out_has "Sunny day" || return 1
}

test_silent_when_hub_fails() {
  make_hub
  HUB_MODE=fail run_motd
  [ "$RC" -eq 0 ] || fail "exit $RC" || return 1
  [ ! -s "$TMP/out" ] || fail "expected no output" || return 1
  [ ! -s "$TMP/err" ] || fail "expected no stderr" || return 1
}

test_silent_when_hub_missing() {
  run_motd
  [ "$RC" -eq 0 ] || fail "exit $RC" || return 1
  [ ! -s "$TMP/out" ] || fail "expected no output" || return 1
}

test_fast_when_hub_hangs() {
  make_hub
  local start=$SECONDS
  HUB_MODE=slow run_motd
  [ $((SECONDS - start)) -le 5 ] || fail "took too long" || return 1
  [ "$RC" -eq 0 ] || fail "exit $RC" || return 1
  [ ! -s "$TMP/out" ] || fail "expected no output" || return 1
}

test_output_capped_at_12_lines() {
  make_hub
  HUB_MODE=noisy run_motd
  [ "$(wc -l <"$TMP/out")" -le 12 ] || fail "more than 12 lines" || return 1
}

# pam_motd runs the fragment as root with PAM_USER set: hub must run as that user, with their
# ~/.local/bin on PATH (that is where `uv tool install` puts it) and their HOME (config.toml).
test_runs_hub_as_login_user_when_root() {
  make_hub
  printf '#!/usr/bin/env bash\necho 0\n' >"$TMP/bin/id" && chmod +x "$TMP/bin/id"
  cat >"$TMP/bin/runuser" <<'STUB'
#!/usr/bin/env bash
# runuser -u USER -- cmd...
echo "$2" >"$RUNUSER_LOG"
shift 3
exec "$@"
STUB
  chmod +x "$TMP/bin/runuser"
  export RUNUSER_LOG="$TMP/runuser.log"
  PAM_USER=$(/usr/bin/id -un) run_motd
  [ "$RC" -eq 0 ] || fail "exit $RC" || return 1
  assert_out_has "Server: ok" || return 1
  [ "$(cat "$RUNUSER_LOG")" = "$(/usr/bin/id -un)" ] || fail "hub not run via runuser as PAM_USER" || return 1
}

test_install_idempotent_and_uninstall() {
  local dir="$TMP/motd.d"
  run_install() { MOTD_DIR=$dir bash "$REPO_ROOT/deploy/install-hub-motd.sh" "$@" >"$TMP/out" 2>"$TMP/err"; }
  run_install || fail "install failed" || return 1
  [ -x "$dir/50-hub" ] || fail "fragment not installed executable" || return 1
  cmp -s "$dir/50-hub" "$REPO_ROOT/deploy/hub-motd.sh" || fail "content differs" || return 1
  run_install || fail "second install failed" || return 1
  [ "$(ls "$dir" | wc -l)" -eq 1 ] || fail "not idempotent" || return 1
  run_install --uninstall || fail "uninstall failed" || return 1
  [ ! -e "$dir/50-hub" ] || fail "still installed" || return 1
  run_install --uninstall || fail "second uninstall failed" || return 1
}

test_install_rejects_unknown_arg() {
  local rc=0
  MOTD_DIR="$TMP/m" bash "$REPO_ROOT/deploy/install-hub-motd.sh" --bogus >"$TMP/out" 2>"$TMP/err" || rc=$?
  [ "$rc" -eq 2 ] || fail "expected 2, got $rc" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_env
  if "$t"; then echo "PASS $t"; else echo "FAIL $t"; failed=$((failed + 1)); fi
  teardown_env
done
[ "$failed" -eq 0 ] || { echo "$failed test(s) failed" >&2; exit 1; }
echo "all passed"
