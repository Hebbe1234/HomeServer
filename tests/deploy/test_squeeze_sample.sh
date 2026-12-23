#!/usr/bin/env bash
# Tests for deploy/squeeze-sample.sh. Run: bash tests/deploy/test_squeeze_sample.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck source=tests/deploy/helpers.bash
source "$REPO_ROOT/tests/deploy/helpers.bash"

setup_sample() {
  setup_env
  OUT="$TMP/squeeze"
  mkdir -p "$OUT"
  export SQUEEZE_DIR="$OUT"
  unset DF_FAIL
  cat >"$TMP/bin/docker" <<'STUB'
#!/usr/bin/env bash
echo "docker $*" >>"$LOG"
case "$1 $2" in
  "system df")
    [ -z "${DF_FAIL:-}" ] || exit 1
    echo '{"Type":"Images","TotalCount":"12","Active":"9","Size":"5.5GB","Reclaimable":"1.2GB (21%)"}'
    echo '{"Type":"Build Cache","TotalCount":"40","Active":"0","Size":"63.5GB","Reclaimable":"63.5GB"}'
    ;;
  "buildx du")
    printf 'ID  RECLAIMABLE SIZE LAST ACCESSED\nReclaimable:\t63.5GB\nTotal:\t\t63.5GB\n'
    ;;
  "stats --no-stream")
    echo '{"Name":"homeserver-app-1","MemUsage":"350MiB / 1GiB","Command":"secret-cmd"}'
    echo '{"Name":"jellyfin","MemUsage":"1.4GiB / 1.5GiB"}'
    ;;
esac
exit 0
STUB
  chmod +x "$TMP/bin/docker"
}

run_sample() {
  set +e
  bash "$REPO_ROOT/deploy/squeeze-sample.sh" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  export RC
  set -e
}

test_writes_documented_keys() {
  setup_sample
  run_sample
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  python3 -I - "$OUT/squeeze-docker.json" <<'PY' || fail "json shape wrong" || return 1
import json, sys
d = json.load(open(sys.argv[1]))
assert set(d) == {"sampled_at", "system_df", "build_cache", "containers"}, d
assert d["build_cache"] == {"bytes": 63_500_000_000, "reclaimable_bytes": 63_500_000_000}, d
assert {r["type"] for r in d["system_df"]} == {"Images", "Build Cache"}
img = next(r for r in d["system_df"] if r["type"] == "Images")
assert img == {"type": "Images", "size_bytes": 5_500_000_000, "reclaimable_bytes": 1_200_000_000}, img
c = {r["name"]: r for r in d["containers"]}
assert c["homeserver-app-1"] == {"name": "homeserver-app-1", "mem_bytes": 350 * 1024**2, "mem_limit_bytes": 1024**3}
assert set(c["jellyfin"]) == {"name", "mem_bytes", "mem_limit_bytes"}
PY
}

test_no_command_lines_in_output() {
  setup_sample
  run_sample
  ! grep -q "secret-cmd" "$OUT/squeeze-docker.json" || fail "command leaked" || return 1
}

test_write_is_atomic_and_leaves_no_temp_files() {
  setup_sample
  run_sample
  [ "$(find "$OUT" -type f | wc -l)" -eq 1 ] || fail "expected only the json file" || return 1
}

test_docker_failure_keeps_previous_file() {
  setup_sample
  echo '{"old":true}' >"$OUT/squeeze-docker.json"
  export DF_FAIL=1
  run_sample
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
  grep -q '"old"' "$OUT/squeeze-docker.json" || fail "previous file replaced" || return 1
  [ "$(find "$OUT" -type f | wc -l)" -eq 1 ] || fail "temp file left behind" || return 1
}

test_missing_directory_fails() {
  setup_sample
  export SQUEEZE_DIR="$TMP/nope"
  run_sample
  [ "$RC" -ne 0 ] || fail "expected non-zero" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  setup_env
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
