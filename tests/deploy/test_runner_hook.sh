#!/usr/bin/env bash
# Tests for deploy/runner-job-started.sh and deploy/install-runner-hook.sh. Run: bash tests/deploy/test_runner_hook.sh
# No root or runner needed: the installer works against temp dirs and a systemctl stub.
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
HOOK="$REPO_ROOT/deploy/runner-job-started.sh"
INSTALL="$REPO_ROOT/deploy/install-runner-hook.sh"
GOOD_REF="Hebbe1234/HomeServer/.github/workflows/deploy.yml@refs/heads/master"

setup_env() {
  TMP=$(mktemp -d)
  export HOOK_LOG="$TMP/hook.log"
  unset GITHUB_EVENT_NAME GITHUB_WORKFLOW_REF GITHUB_REPOSITORY
}
teardown_env() { rm -rf "$TMP"; }

run_hook() {
  RC=0
  bash "$HOOK" >"$TMP/out" 2>"$TMP/err" || RC=$?
}

test_allows_deploy_workflow_on_master() {
  export GITHUB_EVENT_NAME=workflow_run GITHUB_WORKFLOW_REF="$GOOD_REF"
  run_hook
  [ "$RC" -eq 0 ] || { echo "expected 0, got $RC"; return 1; }
}

test_rejects_other_workflow() {
  export GITHUB_EVENT_NAME=workflow_run GITHUB_WORKFLOW_REF="Hebbe1234/HomeServer/.github/workflows/evil.yml@refs/heads/master"
  run_hook
  [ "$RC" -ne 0 ] || { echo "expected rejection"; return 1; }
  grep -q "rejected" "$TMP/err" || { echo "no reason on stderr"; return 1; }
}

test_rejects_deploy_workflow_from_other_branch() {
  export GITHUB_EVENT_NAME=workflow_run GITHUB_WORKFLOW_REF="Hebbe1234/HomeServer/.github/workflows/deploy.yml@refs/heads/feature"
  run_hook
  [ "$RC" -ne 0 ] || { echo "expected rejection"; return 1; }
}

test_rejects_pull_request_event() {
  export GITHUB_EVENT_NAME=pull_request GITHUB_WORKFLOW_REF="$GOOD_REF"
  run_hook
  [ "$RC" -ne 0 ] || { echo "expected rejection"; return 1; }
}

test_rejects_other_repository() {
  export GITHUB_EVENT_NAME=workflow_run GITHUB_WORKFLOW_REF="Evil/HomeServer/.github/workflows/deploy.yml@refs/heads/master"
  run_hook
  [ "$RC" -ne 0 ] || { echo "expected rejection"; return 1; }
}

test_fails_closed_when_variables_missing() {
  run_hook
  [ "$RC" -ne 0 ] || { echo "expected rejection when env is empty"; return 1; }
  grep -q "GITHUB_WORKFLOW_REF" "$HOOK_LOG" || { echo "missing vars not logged for diagnosis"; return 1; }
}

test_logs_decision_without_dumping_environment() {
  export GITHUB_EVENT_NAME=workflow_run GITHUB_WORKFLOW_REF="$GOOD_REF" SECRET_TOKEN=s3cret-value
  run_hook
  grep -q "allowed" "$HOOK_LOG" || { echo "decision not logged"; return 1; }
  ! grep -q "s3cret-value" "$HOOK_LOG" "$TMP/out" "$TMP/err" || { echo "environment leaked"; return 1; }
}

mk_installer_env() {
  mkdir -p "$TMP/bin" "$TMP/runner" "$TMP/lib" "$TMP/systemd"
  echo "actions.runner.Hebbe1234-HomeServer.test.service" >"$TMP/runner/.service"
  printf '#!/usr/bin/env bash\necho "systemctl $*" >>"%s/calls.log"\n' "$TMP" >"$TMP/bin/systemctl"
  chmod +x "$TMP/bin/systemctl"
  export PATH="$TMP/bin:$PATH" RUNNER_DIR="$TMP/runner" HOOK_INSTALL_DIR="$TMP/lib" SYSTEMD_DIR="$TMP/systemd" INSTALL_EUID=0 INSTALL_SKIP_CHOWN=1 HOOK_LOG="$TMP/hook.log"
}

run_install() {
  RC=0
  bash "$INSTALL" >"$TMP/out" 2>"$TMP/err" || RC=$?
}

test_installer_copies_hook_and_writes_dropin() {
  mk_installer_env
  run_install
  [ "$RC" -eq 0 ] || { echo "expected 0, got $RC: $(cat "$TMP/err")"; return 1; }
  cmp -s "$HOOK" "$TMP/lib/runner-job-started.sh" || { echo "hook not copied"; return 1; }
  local d="$TMP/systemd/actions.runner.Hebbe1234-HomeServer.test.service.d/job-hook.conf"
  grep -q "ACTIONS_RUNNER_HOOK_JOB_STARTED=$TMP/lib/runner-job-started.sh" "$d" || { echo "drop-in wrong"; return 1; }
  grep -q "systemctl daemon-reload" "$TMP/calls.log" || { echo "no daemon-reload"; return 1; }
  grep -q "systemctl restart actions.runner" "$TMP/calls.log" || { echo "runner not restarted"; return 1; }
}

test_installer_is_idempotent() {
  mk_installer_env
  run_install
  run_install
  [ "$RC" -eq 0 ] || { echo "second run failed"; return 1; }
  [ "$(grep -c ACTIONS_RUNNER_HOOK_JOB_STARTED "$TMP"/systemd/*.d/job-hook.conf)" -eq 1 ] || { echo "duplicate lines"; return 1; }
}

test_installer_requires_root() {
  mk_installer_env
  export INSTALL_EUID=1000
  run_install
  [ "$RC" -ne 0 ] || { echo "expected failure"; return 1; }
  grep -q "root" "$TMP/err" || { echo "no root message"; return 1; }
}

test_installer_requires_installed_runner_service() {
  mk_installer_env
  rm "$TMP/runner/.service"
  run_install
  [ "$RC" -ne 0 ] || { echo "expected failure"; return 1; }
  grep -q "svc.sh install" "$TMP/err" || { echo "no hint"; return 1; }
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_env
  if "$t"; then echo "PASS $t"; else echo "FAIL $t"; failed=$((failed + 1)); fi
  teardown_env
done
[ "$failed" -eq 0 ] || { echo "$failed test(s) failed" >&2; exit 1; }
echo "all passed"
