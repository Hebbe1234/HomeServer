# shellcheck shell=bash
# Helpers for deploy script tests: PATH stubs for git, docker, curl and sleep that log every call.
# Behaviour is controlled with env vars: PREV_SHA, UP_FAIL_ON (compose-up call numbers that fail,
# space separated), HEALTH_BODY.

setup_env() {
  TMP=$(mktemp -d)
  export DEPLOY_DIR="$TMP/deploy"
  export LOG="$TMP/calls.log"
  export STATE="$TMP"
  mkdir -p "$DEPLOY_DIR" "$TMP/bin"
  : >"$LOG"
  export PREV_SHA="prevsha111"
  export UP_FAIL_ON=""
  export HEALTH_BODY='{"status":"ok","db":"up"}'
  export HEALTH_RETRIES=3
  export HEALTH_SLEEP=0
  unset HEALTH_URL HOMESERVER_PORT HEALTH_UP_ONLY_FOR VERIFY_FAIL

  cat >"$TMP/bin/git" <<'STUB'
#!/usr/bin/env bash
echo "git $*" >>"$LOG"
if [ "$1 $2" = "rev-parse --verify" ]; then
  [ -z "${VERIFY_FAIL:-}" ] || exit 128
  # shellcheck disable=SC2016
  echo "${@: -1}" | sed 's/\^{commit}$//'
  exit 0
fi
if [ "$1" = "rev-parse" ]; then
  [ -n "$PREV_SHA" ] && echo "$PREV_SHA" && exit 0
  exit 128
fi
exit 0
STUB
  cat >"$TMP/bin/docker" <<'STUB'
#!/usr/bin/env bash
echo "docker $*" >>"$LOG"
if [ "$1 $2" = "compose up" ]; then
  n=$(($(cat "$STATE/up_count" 2>/dev/null || echo 0) + 1))
  echo "$n" >"$STATE/up_count"
  for f in $UP_FAIL_ON; do [ "$f" = "$n" ] && exit 1; done
fi
exit 0
STUB
  cat >"$TMP/bin/curl" <<'STUB'
#!/usr/bin/env bash
echo "curl $*" >>"$LOG"
# Health only reports up while the sha under test is checked out.
if [ -n "${HEALTH_UP_ONLY_FOR:-}" ]; then
  last=$(grep '^git checkout' "$LOG" | tail -n 1)
  case "$last" in *"$HEALTH_UP_ONLY_FOR") ;; *) exit 22 ;; esac
fi
[ -n "$HEALTH_BODY" ] || exit 22
echo "$HEALTH_BODY"
STUB
  cat >"$TMP/bin/sleep" <<'STUB'
#!/usr/bin/env bash
echo "sleep $*" >>"$LOG"
STUB
  chmod +x "$TMP"/bin/*
  export PATH="$TMP/bin:$PATH"
}

teardown_env() {
  rm -rf "$TMP"
}

run_deploy() {
  set +e
  bash "$REPO_ROOT/deploy/deploy.sh" "$@" >"$TMP/out" 2>"$TMP/err"
  RC=$? # used by tests (sourced)
  export RC
  set -e
}

fail() {
  echo "  FAIL: $*" >&2
  echo "  --- calls ---" >&2
  sed 's/^/  /' "$LOG" >&2
  echo "  --- stdout ---" >&2
  sed 's/^/  /' "$TMP/out" >&2
  echo "  --- stderr ---" >&2
  sed 's/^/  /' "$TMP/err" >&2
  return 1
}

assert_log_has() { grep -qE -- "$1" "$LOG" || fail "log missing: $1"; }
assert_log_lacks() { ! grep -qE -- "$1" "$LOG" || fail "log unexpectedly has: $1"; }
assert_err_has() { grep -q -- "$1" "$TMP/err" || fail "stderr missing: $1"; }
assert_out_has() { grep -q -- "$1" "$TMP/out" || fail "stdout missing: $1"; }

# Backup test environment: reuses setup_env, then replaces the docker stub with a pg_dump stand-in.
# DOCKER_FAIL=1 makes docker exit 1 (db container down); DOCKER_EXIT=N exits N after printing the dump (partial dump); DOCKER_SQL is the "dump" it prints.
setup_backup_env() {
  setup_env
  export BACKUP_DIR="$TMP/backups"
  export KEEP=14
  export DOCKER_FAIL="" DOCKER_EXIT="" DOCKER_SQL="-- dump
CREATE TABLE t (id int);"
  cat >"$TMP/bin/docker" <<'STUB'
#!/usr/bin/env bash
echo "docker $*" >>"$LOG"
echo "cwd $PWD" >>"$LOG"
[ -z "${DOCKER_FAIL:-}" ] || { echo "service db is not running" >&2; exit 1; }
printf '%s\n' "$DOCKER_SQL"
exit "${DOCKER_EXIT:-0}"
STUB
  chmod +x "$TMP/bin/docker"
}

run_backup() {
  set +e
  bash "$REPO_ROOT/deploy/backup.sh" "$@" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  export RC
  set -e
}
