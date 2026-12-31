# shellcheck shell=bash
# Helpers for deploy script tests: PATH stubs for git, docker, curl and sleep that log every call.
# Behaviour is controlled with env vars: PREV_SHA, UP_FAIL_ON (compose-up call numbers that fail,
# space separated), SERVICE_FAIL (services whose own `compose up <service>` fails), HEALTH_BODY, PRUNE_FAIL (docker image prune exits 1), GIT_BROKEN (every git
# rev-parse fails with a "dubious ownership" error, as when run as the wrong user), NOT_ON_MASTER (the sha
# is not an ancestor of origin/master), OLDER_THAN_DEPLOYED (the sha is an ancestor of the deployed commit).

setup_env() {
  TMP=$(mktemp -d)
  export DEPLOY_DIR="$TMP/deploy"
  export LOG="$TMP/calls.log"
  export STATE="$TMP"
  mkdir -p "$DEPLOY_DIR" "$TMP/bin"
  : >"$LOG"
  : >"$DEPLOY_DIR/.env"
  export PREV_SHA="prevsha111"
  export UP_FAIL_ON=""
  export HEALTH_BODY='{"status":"ok","db":"up"}'
  export HEALTH_RETRIES=3
  export HEALTH_SLEEP=0
  mkdir -p "$DEPLOY_DIR/deploy"
  cp "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/deploy/grafana-view.sql" "$DEPLOY_DIR/deploy/" 2>/dev/null || true
  export BACKUP_SCRIPT="$TMP/backup-stub.sh"
  # shellcheck disable=SC2016 # expanded when the stub runs
  printf '#!/usr/bin/env bash\necho backup-stub >>"$LOG"\n[ -z "${BACKUP_FAIL:-}" ] || { echo "backup failed (stub)" >&2; exit 1; }\n' >"$BACKUP_SCRIPT"
  unset VIEW_ABSENT VIEW_APPLY_FAIL FRESH_INSTALL NO_CONTAINERS BACKUP_FAIL DEPLOY_PULL BUILD_FAIL COMPOSE_CONFIG_FAIL HEALTH_URL HOMESERVER_PORT HEALTH_UP_ONLY_FOR VERIFY_FAIL PRUNE_FAIL BUILDER_PRUNE_FAIL BUILDER_PRUNE_FREED BUILD_CACHE_CAP_GB BUILD_CACHE_TOTAL GIT_BROKEN NOT_ON_MASTER OLDER_THAN_DEPLOYED SERVICE_FAIL SERVICE_FAIL_ONCE

  cat >"$TMP/bin/git" <<'STUB'
#!/usr/bin/env bash
echo "git $*" >>"$LOG"
if [ "$1" = "rev-parse" ] && [ -n "${GIT_BROKEN:-}" ]; then
  echo "fatal: detected dubious ownership in repository (stub)" >&2
  exit 128
fi
if [ "$1 $2" = "rev-parse --verify" ]; then
  [ -z "${VERIFY_FAIL:-}" ] || exit 128
  # shellcheck disable=SC2016
  echo "${@: -1}" | sed 's/\^{commit}$//'
  exit 0
fi
if [ "$1 $2" = "merge-base --is-ancestor" ]; then
  if [ "$4" = "origin/master" ]; then [ -z "${NOT_ON_MASTER:-}" ]; exit; fi
  [ -n "${OLDER_THAN_DEPLOYED:-}" ]; exit
fi
if [ "$1 $2" = "rev-parse --git-dir" ]; then
  echo .git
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
  for f in ${SERVICE_FAIL:-}; do [ "$f" = "${@: -1}" ] && exit 1; done
  # SERVICE_FAIL_ONCE: that service's first `compose up <service>` fails, later ones work.
  if [ "${@: -1}" = "${SERVICE_FAIL_ONCE:-}" ] && [ ! -e "$STATE/failed_once" ]; then
    : >"$STATE/failed_once"
    exit 1
  fi
fi
if [ "$1 $2 $3" = "compose config --services" ]; then
  printf 'db\napp\ngluetun\ncaddy\n'
  exit 0
fi
if [ "$1 $2" = "compose build" ] && [ -n "${BUILD_FAIL:-}" ]; then
  exit 1
fi
if [ "$1 $2" = "compose config" ] && [ -n "${COMPOSE_CONFIG_FAIL:-}" ]; then
  echo "invalid compose file (stub)" >&2
  exit 1
fi
# FRESH_INSTALL=1: no compose container and no compose volume exists yet (first deploy on a new server).
# NO_CONTAINERS=1 alone: containers were removed (compose down) but the data volumes remain.
if [ "$1 $2 $3" = "compose ps -aq" ]; then
  [ -n "${FRESH_INSTALL:-}${NO_CONTAINERS:-}" ] || echo "dbcontainer"
  exit 0
fi
if [ "$1 $2 $3" = "volume ls -q" ]; then
  [ -n "${FRESH_INSTALL:-}" ] || echo "homeserver_pgdata"
  exit 0
fi
# Grafana view refresh after a deploy: the existence probe prints t (or f with VIEW_ABSENT=1); the
# apply call reads the SQL from stdin into $STATE/view.sql and fails with VIEW_APPLY_FAIL=1.
if [ "$1 $2 $3" = "compose exec -T" ]; then
  case "$*" in
    *to_regclass*) [ -n "${VIEW_ABSENT:-}" ] && echo f || echo t; exit 0 ;;
    *ON_ERROR_STOP*)
      cat >"$STATE/view.sql"
      [ -z "${VIEW_APPLY_FAIL:-}" ] || { echo "psql failed (stub)" >&2; exit 1; }
      exit 0 ;;
  esac
fi
if [ "$1 $2" = "buildx du" ]; then
  printf 'Reclaimable:\t1GB\nTotal:\t\t%s\n' "${BUILD_CACHE_TOTAL:-12.01GB}"
  exit 0
fi
if [ "$1 $2" = "builder prune" ]; then
  [ -z "${BUILDER_PRUNE_FAIL:-}" ] || { echo "builder prune failed (stub)" >&2; exit 1; }
  printf 'ID\tRECLAIMABLE\tSIZE\nTotal:\t%s\n' "${BUILDER_PRUNE_FREED:-2.5GB}"
  exit 0
fi
if [ "$1 $2" = "image prune" ] && [ -n "${PRUNE_FAIL:-}" ]; then
  echo "prune failed (stub)" >&2
  exit 1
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
  unset SIZE_LOG SIZE_LOG_KEEP
  export BACKUP_DIR="$TMP/backups"
  export KEEP=14
  export ARCHIVE_DIR="$TMP/no-archive" ARCHIVE_MAX_BYTES=1000000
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

# Bootstrap test environment: a hermetic PATH ($TMP/bin only) holding stubs for every system command
# bootstrap.sh uses that needs root/network, plus symlinks to the real harmless tools. All paths the
# script writes are redirected into $TMP via DEPLOY_DIR, BACKUP_DIR, RUNNER_HOME, SYSTEMD_DIR.
# Knobs: CLONE_FAIL=1, ARCH (uname -m), SHA_OUT (what sha256sum reports), BOOTSTRAP_EUID, BOOT_STDIN,
# BOOTSTRAP_TTY=1 (treat stdin as a terminal), BOOTSTRAP_ASSUME_YES, RUNNER_DOCKER_FAIL=1 (docker fails
# when run through runuser), make_snap_docker and friends (real symlink layouts, see below).
setup_bootstrap_env() {
  TMP=$(mktemp -d)
  export LOG="$TMP/calls.log" STATE="$TMP"
  export DEPLOY_DIR="$TMP/opt/homeserver" BACKUP_DIR="$TMP/backups" RUNNER_HOME="$TMP/home/runner"
  export SYSTEMD_DIR="$TMP/systemd" RUNNER_USER="homeserver-runner"
  export BOOTSTRAP_EUID=0 RUNNER_TOKEN="tok-SECRET-4f9a1c" CLONE_FAIL="" ARCH="x86_64" BOOT_STDIN=/dev/null
  export CONFIG_FAIL=""
  unset RUNNER_DIR DRY_RUN REPO_URL RUNNER_URL BOOTSTRAP_TTY BOOTSTRAP_ASSUME_YES RUNNER_DOCKER_FAIL SNAP_ROOT BOOT_PATH_PREFIX
  SHA_X64=$(grep -m1 '^RUNNER_SHA256_X64=' "$REPO_ROOT/deploy/bootstrap.sh" | cut -d'"' -f2 || true)
  export SHA_X64 SHA_OUT="$SHA_X64"
  mkdir -p "$TMP/bin" "$SYSTEMD_DIR" "$TMP/fixture/deploy"
  : >"$LOG"
  cp "$REPO_ROOT/.env.example" "$TMP/fixture/.env.example"
  cp "$REPO_ROOT"/deploy/homeserver-backup* "$TMP/fixture/deploy/"
  echo "fake runner tarball" >"$TMP/fixture.tgz"

  local t
  for t in bash env cat sed awk grep mkdir rm mv cp chmod mktemp openssl head tr cut stat find sort dirname \
    basename cmp ls wc hostname printf touch rmdir ln readlink sleep tail; do
    ln -sf "$(command -v "$t")" "$TMP/bin/$t"
  done
  stub() { # stub NAME  (body on stdin; every stub logs its call line first)
    { echo '#!/usr/bin/env bash'; echo "echo \"$1 \$*\" >>\"\$LOG\""; cat; } >"$TMP/bin/$1"
    chmod +x "$TMP/bin/$1"
  }
  stub id <<'S'
[ -e "$STATE/user_exists" ]
S
  stub useradd <<'S'
touch "$STATE/user_exists"
S
  stub usermod </dev/null
  stub getent <<'S'
echo "docker:x:999:"
S
  stub chown </dev/null
  stub systemctl </dev/null
  stub docker <<'S'
# RUNNER_DOCKER_FAIL: fail when the previous logged call was the runuser that launched this docker.
[ -z "${RUNNER_DOCKER_FAIL:-}" ] || ! tail -n 2 "$LOG" | head -n 1 | grep -q '^runuser ' || exit 1
S
  stub sha256sum <<'S'
echo "$SHA_OUT  $1"
S
  stub uname <<'S'
echo "$ARCH"
S
  stub ssh-keyscan <<'S'
echo "github.com ssh-ed25519 AAAAfakehostkey"
S
  stub ssh-keygen <<'S'
while [ $# -gt 0 ]; do [ "$1" = -f ] && f=$2; shift; done
echo "PRIVATE-KEY-MATERIAL" >"$f"
echo "ssh-ed25519 AAAAfakepublic deploy" >"$f.pub"
S
  stub runuser <<'S'
shift 2 # -u USER
[ "$1" != -- ] || shift
exec "$@"
S
  stub git <<'S'
if [ "$1" = clone ]; then
  [ -z "$CLONE_FAIL" ] || { echo "fatal: could not read from remote" >&2; exit 128; }
  cp -a "$STATE/fixture/." "${@: -1}/" && mkdir -p "${@: -1}/.git"
fi
S
  stub curl <<'S'
while [ $# -gt 0 ]; do [ "$1" = -o ] && o=$2; shift; done
cp "$STATE/fixture.tgz" "$o"
S
  mkdir -p "$TMP/templates/bin"
  cat >"$TMP/templates/config.sh" <<'C'
#!/usr/bin/env bash
echo "config.sh $* token_env=${ACTIONS_RUNNER_INPUT_TOKEN:+set}" >>"$LOG"
if [ -n "${CONFIG_FAIL:-}" ]; then echo "Error: Failed to register runner (stub)"; exit 1; fi
echo "Runner successfully added (stub)"
touch "$PWD/.runner"
C
  cat >"$TMP/templates/svc.sh" <<'C'
#!/usr/bin/env bash
echo "svc.sh $*" >>"$LOG"
case "$1" in
  install) touch "$PWD/.service" ;;
  start) touch "$STATE/svc_running" ;;
  status) [ -e "$PWD/.service" ] ;; # real template: 1 only when the unit is missing, else 0 (running or not)
esac
C
  cat >"$TMP/templates/bin/installdependencies.sh" <<'C'
#!/usr/bin/env bash
echo "installdependencies.sh $* frontend=${DEBIAN_FRONTEND:-}" >>"$LOG"
C
  stub tar <<'S'
while [ $# -gt 0 ]; do [ "$1" = -C ] && d=$2; shift; done
mkdir -p "$d/bin"
cp "$STATE/templates/config.sh" "$STATE/templates/svc.sh" "$d/"
cp "$STATE/templates/bin/installdependencies.sh" "$d/bin/"
chmod +x "$d/config.sh" "$d/svc.sh" "$d/bin/installdependencies.sh"
S
}

# Real symlink layouts for the snap check (nothing is faked; SNAP_ROOT stands in for /snap). Each puts a
# directory first on PATH via BOOT_PATH_PREFIX; the default docker stub is copied to the real target.
# make_snap_docker:     modern snap: <SNAP_ROOT>/bin/docker -> <tmp>/usr/bin/snap (a file named snap)
# make_old_snap_docker: older snap: <tmp>/pbin/docker -> <SNAP_ROOT>/docker/2915/bin/docker
# make_alt_docker:      non-snap: <tmp>/alt/docker -> <tmp>/etc/alternatives/docker -> <tmp>/usr/bin/docker
make_snap_docker() {
  export SNAP_ROOT="$TMP/snap"
  mkdir -p "$TMP/snap/bin" "$TMP/usr/bin"
  cp "$TMP/bin/docker" "$TMP/usr/bin/snap"
  ln -s "$TMP/usr/bin/snap" "$TMP/snap/bin/docker"
  export BOOT_PATH_PREFIX="$TMP/snap/bin"
}
make_old_snap_docker() {
  export SNAP_ROOT="$TMP/snap"
  mkdir -p "$TMP/snap/docker/2915/bin" "$TMP/pbin"
  cp "$TMP/bin/docker" "$TMP/snap/docker/2915/bin/docker"
  ln -s "$TMP/snap/docker/2915/bin/docker" "$TMP/pbin/docker"
  export BOOT_PATH_PREFIX="$TMP/pbin"
}
make_alt_docker() {
  export SNAP_ROOT="$TMP/snap"
  mkdir -p "$TMP/usr/bin" "$TMP/etc/alternatives" "$TMP/alt"
  cp "$TMP/bin/docker" "$TMP/usr/bin/docker"
  ln -s "$TMP/usr/bin/docker" "$TMP/etc/alternatives/docker"
  ln -s "$TMP/etc/alternatives/docker" "$TMP/alt/docker"
  export BOOT_PATH_PREFIX="$TMP/alt"
}

# An already registered runner (as left by config.sh); $1=with-service also marks the service installed.
make_configured_runner() {
  local d="$RUNNER_HOME/actions-runner"
  mkdir -p "$d"
  cp "$TMP/templates/svc.sh" "$d/"
  chmod +x "$d/svc.sh"
  touch "$d/.runner"
  [ "${1:-}" != with-service ] || touch "$d/.service"
}

# Pre-existing install: repo checked out, as after a first successful bootstrap run.
preinstall_repo() {
  mkdir -p "$DEPLOY_DIR/.git" "$DEPLOY_DIR/deploy"
  cp "$TMP/fixture/.env.example" "$DEPLOY_DIR/"
  cp "$TMP"/fixture/deploy/* "$DEPLOY_DIR/deploy/"
}

run_bootstrap() {
  set +e
  PATH="${BOOT_PATH_PREFIX:+$BOOT_PATH_PREFIX:}$TMP/bin" "$TMP/bin/bash" "$REPO_ROOT/deploy/bootstrap.sh" "$@" <"$BOOT_STDIN" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  export RC
  set -e
}
