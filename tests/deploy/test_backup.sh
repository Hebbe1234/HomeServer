#!/usr/bin/env bash
# Tests for deploy/backup.sh and its systemd units. Run: bash tests/deploy/test_backup.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

make_old_backups() {
  mkdir -p "$BACKUP_DIR"
  local i
  for i in $(seq 1 "$1"); do
    printf 'old %s\n' "$i" | gzip >"$BACKUP_DIR/homeserver-20200101-0000$(printf '%02d' "$i").sql.gz"
  done
}

count_backups() { find "$BACKUP_DIR" -maxdepth 1 -name 'homeserver-*.sql.gz' | wc -l; }

test_backup_creates_gz_and_prunes_to_keep() {
  make_old_backups 16
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(count_backups)" -eq 14 ] || fail "expected 14 backups, got $(count_backups)" || return 1
  [ ! -e "$BACKUP_DIR/homeserver-20200101-000001.sql.gz" ] || fail "oldest should be pruned" || return 1
  [ ! -e "$BACKUP_DIR/homeserver-20200101-000003.sql.gz" ] || fail "3rd oldest should be pruned" || return 1
  [ -e "$BACKUP_DIR/homeserver-20200101-000004.sql.gz" ] || fail "4th oldest should remain" || return 1
  find "$BACKUP_DIR" -name 'homeserver-*.sql.gz' ! -name 'homeserver-20200101-*' | grep -q . || fail "new backup missing" || return 1
}

test_backup_fails_when_db_down() {
  make_old_backups 3
  export DOCKER_FAIL=1 KEEP=1
  local before after
  before=$(find "$BACKUP_DIR" -type f | sort)
  run_backup
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  after=$(find "$BACKUP_DIR" -type f | sort)
  [ "$before" = "$after" ] || fail "files changed: before=[$before] after=[$after]" || return 1
  [ "$(count_backups)" -eq 3 ] || fail "existing backups must survive" || return 1
}

test_backup_fails_on_empty_dump() {
  export DOCKER_SQL=""
  # an empty line is still output; make docker print nothing at all
  cat >"$TMP/bin/docker" <<'STUB'
#!/usr/bin/env bash
exit 0
STUB
  run_backup
  [ "$RC" -ne 0 ] || fail "expected non-zero exit for empty dump" || return 1
  [ -z "$(find "$BACKUP_DIR" -type f)" ] || fail "no files may be left behind" || return 1
}

# The app container (another user) lists this directory for the backup freshness check, so it must
# be readable; the dumps themselves stay private.
test_backup_dir_listable_but_dumps_private() {
  export BACKUP_DIR="$TMP/new/backups"
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(stat -c %a "$BACKUP_DIR")" = "755" ] || fail "dir mode is $(stat -c %a "$BACKUP_DIR")" || return 1
  local f
  f=$(find "$BACKUP_DIR" -name 'homeserver-*.sql.gz')
  [ "$(stat -c %a "$f")" = "600" ] || fail "file mode is $(stat -c %a "$f")" || return 1
}

test_backup_ignores_unrelated_files() {
  make_old_backups 3
  echo hi >"$BACKUP_DIR/notes.txt"
  echo hi >"$BACKUP_DIR/other.sql.gz"
  export KEEP=1
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ -e "$BACKUP_DIR/notes.txt" ] || fail "notes.txt was deleted" || return 1
  [ -e "$BACKUP_DIR/other.sql.gz" ] || fail "other.sql.gz was deleted" || return 1
  [ "$(count_backups)" -eq 1 ] || fail "expected 1 backup, got $(count_backups)" || return 1
}

test_backup_never_reads_env_file() {
  local canary="canary-s3cr3t-pw"
  echo "POSTGRES_PASSWORD=$canary" >"$DEPLOY_DIR/.env"
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  ! grep -rq -- "$canary" "$TMP/out" "$TMP/err" "$LOG" || fail "canary leaked" || return 1
  # shellcheck disable=SC2016 # literal $ expected
  assert_log_has '^docker compose exec -T db sh -c pg_dump -U "\$POSTGRES_USER" "\$POSTGRES_DB"$' || return 1
  assert_log_has "^cwd $DEPLOY_DIR$" || return 1
}

test_backup_content_is_valid_gzip() {
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  local f
  f=$(find "$BACKUP_DIR" -name 'homeserver-*.sql.gz')
  gzip -t "$f" || fail "not valid gzip" || return 1
  [ "$(gunzip -c "$f")" = "$DOCKER_SQL" ] || fail "content mismatch" || return 1
}

test_backup_fails_on_partial_dump() {
  make_old_backups 3
  export DOCKER_SQL="-- partial
CREATE TABLE t (id int);" DOCKER_EXIT=1
  run_backup
  [ "$RC" -ne 0 ] || fail "expected non-zero exit for truncated dump" || return 1
  [ "$(count_backups)" -eq 3 ] || fail "partial dump must not be kept" || return 1
  [ "$(find "$BACKUP_DIR" -type f | wc -l)" -eq 3 ] || fail "no temp file may remain" || return 1
}

test_backup_never_prunes_new_file_when_clock_is_behind() {
  make_old_backups 3
  printf '#!/usr/bin/env bash\necho 20000101-000000\n' >"$TMP/bin/date"
  chmod +x "$TMP/bin/date"
  export KEEP=3
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ -e "$BACKUP_DIR/homeserver-20000101-000000.sql.gz" ] || fail "new backup was pruned" || return 1
  [ "$(count_backups)" -eq 3 ] || fail "expected 3 backups, got $(count_backups)" || return 1
}

test_backup_operator_file_kept_and_not_counted() {
  make_old_backups 3
  echo keep >"$BACKUP_DIR/homeserver-pre-upgrade.sql.gz"
  export KEEP=2
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ -e "$BACKUP_DIR/homeserver-pre-upgrade.sql.gz" ] || fail "operator file deleted" || return 1
  [ "$(find "$BACKUP_DIR" -name 'homeserver-[0-9]*.sql.gz' | wc -l)" -eq 2 ] || fail "expected 2 timestamped backups" || return 1
}

make_archive() { # dir, number of 1000-byte files
  mkdir -p "$1"
  local i
  for i in $(seq 1 "$2"); do head -c 1000 /dev/zero | tr '\0' 'a' >"$1/$i.html"; done
}

count_archives() { find "$BACKUP_DIR" -maxdepth 1 -name 'archive-*.tar.gz' | wc -l; }

test_backup_includes_archive_under_cap() {
  export ARCHIVE_DIR="$TMP/archive" ARCHIVE_MAX_BYTES=10000
  make_archive "$ARCHIVE_DIR" 3
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(count_archives)" -eq 1 ] || fail "expected 1 archive backup" || return 1
  local f
  f=$(find "$BACKUP_DIR" -name 'archive-*.tar.gz')
  [ "$(tar -tzf "$f" | grep -c '\.html$')" -eq 3 ] || fail "archive content wrong" || return 1
  [ "$(stat -c %a "$f")" = "600" ] || fail "archive mode" || return 1
}

test_backup_skips_archive_over_cap() {
  export ARCHIVE_DIR="$TMP/archive" ARCHIVE_MAX_BYTES=2000
  make_archive "$ARCHIVE_DIR" 3
  run_backup
  [ "$RC" -eq 0 ] || fail "db backup must still succeed, got $RC" || return 1
  [ "$(count_backups)" -eq 1 ] || fail "db backup missing" || return 1
  [ "$(count_archives)" -eq 0 ] || fail "archive must be skipped over the cap" || return 1
  grep -q 'archive.*skipped' "$TMP/err" "$TMP/out" || fail "no skip message" || return 1
}

test_backup_without_archive_dir_is_fine() {
  export ARCHIVE_DIR="$TMP/nope"
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(count_archives)" -eq 0 ] || fail "no archive expected" || return 1
}

test_backup_prunes_old_archive_backups() {
  export ARCHIVE_DIR="$TMP/archive" ARCHIVE_MAX_BYTES=10000 KEEP=2
  make_archive "$ARCHIVE_DIR" 1
  mkdir -p "$BACKUP_DIR"
  local i
  for i in 1 2 3; do echo x >"$BACKUP_DIR/archive-20200101-00000$i.tar.gz"; done
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(count_archives)" -eq 2 ] || fail "expected 2 archive backups, got $(count_archives)" || return 1
  [ ! -e "$BACKUP_DIR/archive-20200101-000001.tar.gz" ] || fail "oldest not pruned" || return 1
}

test_backup_appends_size_and_duration_to_log() {
  export ARCHIVE_DIR="$TMP/archive" ARCHIVE_MAX_BYTES=10000
  make_archive "$ARCHIVE_DIR" 2
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  run_backup
  local log="$BACKUP_DIR/backup-sizes.log" dump
  [ "$(wc -l <"$log")" -eq 2 ] || fail "expected 2 log lines, got $(wc -l <"$log")" || return 1
  dump=$(stat -c %s "$(find "$BACKUP_DIR" -name 'homeserver-*.sql.gz' | sort | tail -n 1)")
  grep -qE "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z dump_bytes=[0-9]+ seconds=[0-9]+ archive_bytes=[0-9]+$" "$log" ||
    fail "bad line: $(cat "$log")" || return 1
  grep -q "dump_bytes=$dump " "$log" || fail "dump size missing: $(cat "$log")" || return 1
}

test_backup_size_log_is_trimmed_and_not_counted_as_backup() {
  export SIZE_LOG_KEEP=3
  local i
  for i in 1 2 3 4; do run_backup; done
  [ "$(wc -l <"$BACKUP_DIR/backup-sizes.log")" -eq 3 ] || fail "log not trimmed" || return 1
  [ -z "$(find "$BACKUP_DIR" -name '.homeserver-tmp.*')" ] || fail "temp file left" || return 1
}

test_backup_size_log_failure_never_fails_backup() {
  export SIZE_LOG="$TMP/no-such-dir/sizes.log"
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(count_backups)" -eq 1 ] || fail "db backup missing" || return 1
}

test_backup_failure_writes_no_size_line() {
  export DOCKER_FAIL=1
  run_backup
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  [ ! -e "$BACKUP_DIR/backup-sizes.log" ] || fail "size line written for a failed backup" || return 1
}

test_unit_files_have_expected_lines() {
  local svc="$REPO_ROOT/deploy/homeserver-backup.service" tim="$REPO_ROOT/deploy/homeserver-backup.timer"
  grep -qx 'ExecStart=/opt/homeserver/deploy/backup.sh' "$svc" || fail "ExecStart" || return 1
  grep -qx 'User=homeserver-runner' "$svc" || fail "User" || return 1
  grep -qx 'Type=oneshot' "$svc" || fail "Type" || return 1
  grep -qx 'OnCalendar=\*-\*-\* 03:30:00' "$tim" || fail "OnCalendar" || return 1
  grep -qx 'Persistent=true' "$tim" || fail "Persistent" || return 1
  grep -qx 'WantedBy=timers.target' "$tim" || fail "WantedBy" || return 1
}

test_backup_waits_for_db_then_succeeds() {
  # db reports not-ready for the first 2 probes, then healthy
  echo 0 >"$TMP/probes"
  cat >"$TMP/bin/docker" <<'STUB'
#!/usr/bin/env bash
echo "docker $*" >>"$LOG"
case "$*" in
  *pg_isready*)
    n=$(($(cat "$TMP/probes") + 1)); echo "$n" >"$TMP/probes"
    [ "$n" -gt 2 ] || exit 2 ;;
  *) printf '%s\n' "$DOCKER_SQL" ;;
esac
STUB
  chmod +x "$TMP/bin/docker"
  export TMP WAIT_TIMEOUT=10 WAIT_INTERVAL=0
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC: $(cat "$TMP/err")" || return 1
  [ "$(cat "$TMP/probes")" -eq 3 ] || fail "expected 3 probes" || return 1
  [ "$(count_backups)" -eq 1 ] || fail "backup missing" || return 1
}

test_backup_db_never_ready_fails_clearly() {
  export DOCKER_FAIL=1 WAIT_TIMEOUT=1 WAIT_INTERVAL=1
  run_backup
  [ "$RC" -ne 0 ] || fail "expected non-zero exit" || return 1
  grep -q 'database not ready' "$TMP/err" || fail "no clear message: $(cat "$TMP/err")" || return 1
}

test_unit_has_retry_and_onfailure() {
  local svc="$REPO_ROOT/deploy/homeserver-backup.service"
  grep -qx 'Restart=on-failure' "$svc" || fail "Restart" || return 1
  grep -q '^RestartSec=' "$svc" || fail "RestartSec" || return 1
  grep -qx 'OnFailure=homeserver-backup-failed.service' "$svc" || fail "OnFailure" || return 1
  grep -q '^StartLimitBurst=' "$svc" || fail "StartLimitBurst" || return 1
  [ -f "$REPO_ROOT/deploy/homeserver-backup-failed.service" ] || fail "notify unit missing" || return 1
}

test_notify_script_logs_and_runs_command() {
  BACKUP_NOTIFY_CMD="echo notified >$TMP/notified" bash "$REPO_ROOT/deploy/backup-notify.sh" >"$TMP/out" 2>"$TMP/err" || fail "notify failed" || return 1
  grep -q 'backup failed' "$TMP/err" || fail "no journal line" || return 1
  [ "$(cat "$TMP/notified")" = notified ] || fail "command not run" || return 1
  # a failing notify command must not break the notify unit, and no command is fine
  BACKUP_NOTIFY_CMD="false" bash "$REPO_ROOT/deploy/backup-notify.sh" >/dev/null 2>&1 || fail "should tolerate failing cmd" || return 1
  env -u BACKUP_NOTIFY_CMD bash "$REPO_ROOT/deploy/backup-notify.sh" >/dev/null 2>&1 || fail "should work without cmd" || return 1
}

test_units_pass_systemd_analyze() {
  command -v systemd-analyze >/dev/null || { echo "skip: no systemd-analyze"; return 0; }
  local d="$TMP/units" out
  mkdir -p "$d"
  cp "$REPO_ROOT"/deploy/homeserver-backup*.service "$REPO_ROOT"/deploy/homeserver-backup.timer "$d/"
  # ExecStart paths do not exist on dev hosts; only complain about unit syntax problems
  out=$(systemd-analyze verify "$d"/homeserver-backup.service "$d"/homeserver-backup-failed.service "$d"/homeserver-backup.timer 2>&1 || true)
  ! grep -Ei 'unknown (key|section)|invalid|failed to parse|bad (unit|setting)' <<<"$out" || fail "$out" || return 1
}

test_backup_makes_no_homeassistant_calls() {
  # Home Assistant was removed (#162): the backup is the Postgres dump only.
  run_backup
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(count_backups)" -eq 1 ] || fail "db backup missing" || return 1
  [ -z "$(find "$BACKUP_DIR" -name 'homeassistant-*' | head -1)" ] || fail "no ha backup expected" || return 1
  ! grep -qi 'homeassistant' "$LOG" || fail "backup still talks to homeassistant: $(grep -i homeassistant "$LOG")" || return 1
  ! grep -qi 'homeassistant' "$TMP/err" || fail "unexpected homeassistant warning" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_backup_env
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
