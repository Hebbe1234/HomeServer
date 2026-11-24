#!/usr/bin/env bash
# Tests for deploy/bootstrap.sh. Run: bash tests/deploy/test_bootstrap.sh
# Everything runs against PATH stubs (no root, docker, systemd or network needed). Note: the stub
# config.sh logs only whether the token env var is set, never its value, so "token absent from the
# stub log" holds by construction; the real assertions are on the script's own stdout/stderr.
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

snapshot() {
  find "$TMP/opt" "$TMP/home" "$TMP/systemd" "$TMP/backups" -type f -exec sha256sum {} + 2>/dev/null | sort
}

test_requires_root() {
  export BOOTSTRAP_EUID=1000
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "root" || return 1
  assert_log_lacks '^useradd' || return 1
}

test_requires_docker() {
  rm "$TMP/bin/docker"
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "Install Docker first" || return 1
}

test_does_not_overwrite_existing_env() {
  preinstall_repo
  printf 'POSTGRES_PASSWORD=mine-keep\nHOMESERVER_HOST=10.0.0.5\n' >"$DEPLOY_DIR/.env"
  cp "$DEPLOY_DIR/.env" "$TMP/env.before"
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  cmp -s "$TMP/env.before" "$DEPLOY_DIR/.env" || fail ".env changed" || return 1
}

test_new_env_gets_random_password_not_printed() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  local pw
  pw=$(sed -n 's/^POSTGRES_PASSWORD=//p' "$DEPLOY_DIR/.env")
  [[ "$pw" =~ ^[0-9a-f]{32}$ ]] || fail "password not 32 hex: '$pw'" || return 1
  ! grep -q change-me "$DEPLOY_DIR/.env" || fail "change-me left in .env" || return 1
  [ "$(stat -c %a "$DEPLOY_DIR/.env")" = 600 ] || fail "mode not 600" || return 1
  ! grep -q "$pw" "$TMP/out" "$TMP/err" || fail "password printed" || return 1
  assert_out_has "HOMESERVER_HOME_LAT" || return 1
  assert_out_has "HOMESERVER_HOST" || return 1
  grep -q "chown ${RUNNER_USER}" "$LOG" || fail "no chown to runner user" || return 1
}

test_skips_runner_registration_when_configured() {
  make_configured_runner with-service
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_log_lacks 'config\.sh' || return 1
  assert_log_lacks '^curl' || return 1
  assert_log_lacks '^tar' || return 1
  assert_log_lacks 'svc\.sh install' || return 1
}

test_rerun_with_runner_but_no_service_installs_service() {
  make_configured_runner
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_log_lacks 'config\.sh' || return 1
  assert_log_lacks '^curl' || return 1
  assert_log_has 'svc\.sh install homeserver-runner' || return 1
  assert_log_has 'svc\.sh start' || return 1
}

test_rerun_with_service_does_not_reinstall() {
  make_configured_runner with-service
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_log_lacks 'svc\.sh install' || return 1
  assert_log_has 'svc\.sh start' || return 1
}

test_rerun_service_installed_but_stopped_starts_it() {
  make_configured_runner with-service # unit exists, not running (no svc_running marker)
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_log_lacks 'svc\.sh install' || return 1
  assert_log_has 'svc\.sh start' || return 1
  assert_log_lacks 'config\.sh' || return 1
}

test_fresh_install_starts_service() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  local i s
  i=$(grep -n '^svc\.sh install' "$LOG" | head -1 | cut -d: -f1)
  s=$(grep -n '^svc\.sh start' "$LOG" | head -1 | cut -d: -f1)
  [ -n "$i" ] && [ -n "$s" ] && [ "$i" -lt "$s" ] || fail "install=$i start=$s" || return 1
}

test_config_failure_prints_hint_and_fails() {
  export CONFIG_FAIL=1
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "runner registration failed: the token may have expired" || return 1
  assert_out_has "Failed to register runner" || return 1
  ! grep -q "tok-SECRET-4f9a1c" "$TMP/out" "$TMP/err" "$LOG" || fail "token leaked" || return 1
  assert_log_lacks 'svc\.sh install' || return 1
}

test_installdependencies_runs_before_config() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  local d c
  d=$(grep -n '^installdependencies\.sh' "$LOG" | head -1 | cut -d: -f1)
  c=$(grep -n '^config\.sh' "$LOG" | head -1 | cut -d: -f1)
  [ -n "$d" ] && [ -n "$c" ] && [ "$d" -lt "$c" ] || fail "order wrong: deps=$d config=$c" || return 1
}

test_empty_token_input_fails() {
  unset RUNNER_TOKEN
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "no registration token given" || return 1
  assert_log_lacks 'config\.sh' || return 1
}

test_pauses_for_env_before_runner_when_interactive() {
  # Interactive and nobody answers (EOF): bootstrap must stop at the .env pause, before any runner work.
  export BOOTSTRAP_TTY=1
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected abort at the pause" || return 1
  assert_out_has "HOMESERVER_HOST" || return 1
  assert_out_has "HOMESERVER_HOME_LAT" || return 1
  assert_log_lacks '^curl' || return 1
  assert_log_lacks '^tar' || return 1
  assert_log_lacks 'config\.sh' || return 1
  assert_log_lacks 'svc\.sh' || return 1
  [ -f "$DEPLOY_DIR/.env" ] || fail ".env should exist before the pause" || return 1
}

test_pause_continues_on_enter_then_reads_token() {
  export BOOTSTRAP_TTY=1
  unset RUNNER_TOKEN
  printf '\ntok-PROMPT-77ee\n' >"$TMP/stdin"
  export BOOT_STDIN="$TMP/stdin"
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_log_has 'config\.sh .*token_env=set' || return 1
  assert_log_has 'svc\.sh start' || return 1
}

test_non_tty_continues_with_loud_warning() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_err_has "WARNING" || return 1
  assert_err_has "not a terminal" || return 1
  assert_log_has 'svc\.sh start' || return 1
}

test_assume_yes_skips_pause_without_waiting() {
  export BOOTSTRAP_TTY=1 BOOTSTRAP_ASSUME_YES=1
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_err_has "WARNING" || return 1
  assert_log_has 'svc\.sh start' || return 1
}

test_no_pause_when_runner_already_registered() {
  make_configured_runner with-service
  export BOOTSTRAP_TTY=1
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  ! grep -q WARNING "$TMP/err" || fail "unexpected warning" || return 1
}

test_dry_run_only_prints_pause() {
  export DRY_RUN=1 BOOTSTRAP_TTY=1
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_out_has "dry-run.*pause" || return 1
}

test_snap_docker_refused() {
  make_snap_docker # /snap/bin/docker -> /usr/bin/snap, as on a real host
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "snap" || return 1
  assert_err_has "docs.docker.com" || return 1
  assert_log_lacks '^useradd' || return 1
}

test_old_snap_layout_refused() {
  make_old_snap_docker # resolves to /snap/docker/<rev>/bin/docker
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "snap" || return 1
  assert_log_lacks '^useradd' || return 1
}

test_docker_under_snap_path_refused() {
  # a plain file reached through /snap/bin (unresolved path rule)
  export SNAP_ROOT="$TMP/snap"
  mkdir -p "$TMP/snap/bin"
  cp "$TMP/bin/docker" "$TMP/snap/bin/docker"
  export BOOT_PATH_PREFIX="$TMP/snap/bin"
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "snap" || return 1
}

test_non_snap_docker_symlink_not_refused() {
  make_alt_docker
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  ! grep -q "snap" "$TMP/err" || fail "wrongly mentioned snap" || return 1
}

test_compose_must_work_as_runner_user() {
  export RUNNER_DOCKER_FAIL=1
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "as homeserver-runner" || return 1
  assert_log_has '^runuser -u homeserver-runner -- docker compose version' || return 1
  assert_log_lacks '^curl' || return 1
  assert_log_lacks 'config\.sh' || return 1
}

test_compose_check_runs_after_user_in_docker_group() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  local m r
  m=$(grep -n '^usermod -aG docker' "$LOG" | head -1 | cut -d: -f1)
  r=$(grep -n '^runuser -u homeserver-runner -- docker compose version' "$LOG" | head -1 | cut -d: -f1)
  [ -n "$m" ] && [ -n "$r" ] && [ "$m" -lt "$r" ] || fail "usermod=$m runuser-check=$r" || return 1
}

test_installdependencies_noninteractive() {
  run_bootstrap
  assert_log_has '^installdependencies\.sh .*frontend=noninteractive$' || return 1
}

test_requires_ssh_tools() {
  rm "$TMP/bin/ssh-keygen"
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "openssh-client" || return 1
}

test_known_hosts_pinned_without_keyscan() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  local kh="$RUNNER_HOME/.ssh/known_hosts"
  grep -qx 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' "$kh" || fail "pinned key missing from known_hosts" || return 1
  ! grep -q AAAAfakehostkey "$kh" || fail "scanned key present" || return 1
  assert_log_lacks 'ssh-keyscan' || return 1
}

test_download_uses_https_only_with_retry() {
  run_bootstrap
  assert_log_has "^curl .*--proto =https .*--retry 3" || return 1
}

test_summary_password_claim_only_for_new_env() {
  run_bootstrap
  assert_out_has "password was generated" || return 1
  teardown_env
  setup_bootstrap_env
  preinstall_repo
  echo "POSTGRES_PASSWORD=x" >"$DEPLOY_DIR/.env"
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "second: $RC" || return 1
  ! grep -qi "password was generated" "$TMP/out" || fail "claims generated for existing .env" || return 1
}

test_registers_runner_with_label_and_service() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_log_has 'config\.sh --unattended --url https://github.com/Hebbe1234/HomeServer .*--labels homeserver' || return 1
  assert_log_has '--replace' || return 1
  assert_log_has 'config\.sh .*token_env=set' || return 1
  assert_log_has 'svc\.sh install homeserver-runner' || return 1
  assert_log_has 'svc\.sh start' || return 1
  assert_log_has 'usermod -aG docker homeserver-runner' || return 1
}

test_never_prints_registration_token() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  ! grep -q "tok-SECRET-4f9a1c" "$TMP/out" "$TMP/err" "$LOG" || fail "token (env) leaked" || return 1
  # silent prompt via stdin
  teardown_env
  setup_bootstrap_env
  unset RUNNER_TOKEN
  printf 'tok-PROMPT-77ee\n' >"$TMP/stdin"
  export BOOT_STDIN="$TMP/stdin"
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0 with prompt, got $RC" || return 1
  assert_log_has 'config\.sh .*token_env=set' || return 1
  ! grep -q "tok-PROMPT-77ee" "$TMP/out" "$TMP/err" "$LOG" || fail "token (prompt) leaked" || return 1
}

test_checksum_mismatch_aborts() {
  export SHA_OUT="0000000000000000000000000000000000000000000000000000000000000000"
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "checksum" || return 1
  assert_log_lacks '^tar' || return 1
  assert_log_lacks 'config\.sh' || return 1
}

test_unsupported_arch_fails() {
  export ARCH=riscv64
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "riscv64" || return 1
  assert_log_lacks 'config\.sh' || return 1
}

test_backup_units_installed_and_timer_enabled() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  cmp -s "$SYSTEMD_DIR/homeserver-backup.service" "$REPO_ROOT/deploy/homeserver-backup.service" || fail "service not installed" || return 1
  cmp -s "$SYSTEMD_DIR/homeserver-backup-failed.service" "$REPO_ROOT/deploy/homeserver-backup-failed.service" || fail "notify unit not installed" || return 1
  cmp -s "$SYSTEMD_DIR/homeserver-backup.timer" "$REPO_ROOT/deploy/homeserver-backup.timer" || fail "timer not installed" || return 1
  assert_log_has 'systemctl daemon-reload' || return 1
  assert_log_has 'systemctl enable --now homeserver-backup\.timer' || return 1
  [ "$(stat -c %a "$BACKUP_DIR")" = 755 ] || fail "backup dir mode" || return 1
  grep -q "chown ${RUNNER_USER}.* $BACKUP_DIR" "$LOG" || fail "backup dir not chowned" || return 1
}

test_rerun_is_idempotent() {
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "first run: $RC" || return 1
  local before after
  before=$(snapshot)
  : >"$LOG"
  unset RUNNER_TOKEN
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "second run: $RC" || return 1
  after=$(snapshot)
  [ "$before" = "$after" ] || fail "files changed on rerun" || return 1
  assert_log_lacks '^useradd' || return 1
  assert_log_lacks 'config\.sh' || return 1
  assert_log_lacks '^git clone' || return 1
  assert_log_lacks '^curl' || return 1
  assert_log_lacks '^ssh-keygen' || return 1
}

test_private_repo_clone_without_credentials_prints_instructions() {
  export CLONE_FAIL=1
  run_bootstrap
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  assert_err_has "deploy key" || return 1
  assert_err_has "ssh-ed25519 AAAAfakepublic" || return 1
  ! grep -q "PRIVATE-KEY-MATERIAL" "$TMP/out" "$TMP/err" || fail "private key printed" || return 1
  [ ! -e "$DEPLOY_DIR" ] || fail "partial DEPLOY_DIR left behind" || return 1
  assert_log_lacks 'config\.sh' || return 1
}

test_dry_run_performs_nothing() {
  export DRY_RUN=1
  run_bootstrap
  [ "$RC" -eq 0 ] || fail "expected 0, got $RC" || return 1
  assert_log_lacks '^(useradd|usermod|git clone|curl|tar|systemctl|ssh-keygen)' || return 1
  [ ! -e "$DEPLOY_DIR" ] || fail "DEPLOY_DIR created" || return 1
  assert_out_has "dry-run" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_bootstrap_env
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
