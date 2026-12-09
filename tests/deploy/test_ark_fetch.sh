#!/usr/bin/env bash
# Tests for deploy/ark-fetch.sh. Run: bash tests/deploy/test_ark_fetch.sh
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
NAME="wikipedia_da_all_maxi_2025-01.zim"

# A fake mirror: curl is a stub that serves files from $TMP/mirror (the URL path after the host) and
# fails with exit 22 for anything missing, like curl -f.
setup() {
  TMP=$(mktemp -d)
  mkdir -p "$TMP/bin" "$TMP/mirror/wikipedia" "$TMP/zims"
  cat >"$TMP/bin/curl" <<'STUB'
#!/usr/bin/env bash
out=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in -o) out=$2; shift ;; -*) ;; *) url=$1 ;; esac
  shift
done
f="$MIRROR_DIR/${url#http://mirror.test/}"
[ -f "$f" ] || exit 22
if [ -n "$out" ]; then cp "$f" "$out"; else cat "$f"; fi
STUB
  chmod +x "$TMP/bin/curl"
  export PATH="$TMP/bin:$PATH" MIRROR_DIR="$TMP/mirror"
  export ARK_ZIM_DIR="$TMP/zims" ARK_MIRROR="http://mirror.test" ARK_ZIMS="$NAME" ARK_ENV_FILE="$TMP/none"
}

publish() { # publish CONTENT [SHA_OF_OTHER_CONTENT]
  printf '%s' "$1" >"$TMP/mirror/wikipedia/$NAME"
  local sum
  sum=$(printf '%s' "${2:-$1}" | sha256sum | awk '{print $1}')
  echo "$sum  $NAME" >"$TMP/mirror/wikipedia/$NAME.sha256"
}

run() {
  set +e
  bash "$REPO_ROOT/deploy/ark-fetch.sh" >"$TMP/out" 2>"$TMP/err"
  RC=$?
  set -e
}

fail() { echo "  FAIL: $*" >&2; cat "$TMP/out" "$TMP/err" >&2; return 1; }

test_good_checksum_installs_the_file() {
  setup; publish "new zim"
  run
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(cat "$ARK_ZIM_DIR/$NAME")" = "new zim" ] || fail "zim not installed" || return 1
}

test_bad_checksum_keeps_the_old_zim() {
  setup; printf 'old zim' >"$ARK_ZIM_DIR/$NAME"
  publish "corrupt zim" "the real zim"
  run
  [ "$RC" -ne 0 ] || fail "expected a non-zero exit" || return 1
  [ "$(cat "$ARK_ZIM_DIR/$NAME")" = "old zim" ] || fail "old zim was overwritten" || return 1
  grep -q "checksum mismatch" "$TMP/err" || fail "no mismatch message" || return 1
  [ "$(ls -A "$ARK_ZIM_DIR" | wc -l)" -eq 1 ] || fail "temp file left behind" || return 1
}

test_bad_checksum_installs_nothing_on_a_fresh_dir() {
  setup; publish "corrupt zim" "the real zim"
  run
  [ "$RC" -ne 0 ] || fail "expected a non-zero exit" || return 1
  [ -z "$(ls -A "$ARK_ZIM_DIR")" ] || fail "bad file was installed" || return 1
}

test_missing_checksum_file_is_refused() {
  setup; publish "new zim"; rm "$TMP/mirror/wikipedia/$NAME.sha256"
  run
  [ "$RC" -ne 0 ] || fail "expected a non-zero exit" || return 1
  [ -z "$(ls -A "$ARK_ZIM_DIR")" ] || fail "unverified file was installed" || return 1
}

test_up_to_date_file_is_not_downloaded_again() {
  setup; publish "same zim"; printf 'same zim' >"$ARK_ZIM_DIR/$NAME"
  rm "$TMP/mirror/wikipedia/$NAME" # a download attempt would now fail
  run
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  grep -q "up to date" "$TMP/out" || fail "no up-to-date message" || return 1
}

test_newer_good_file_replaces_the_old_one() {
  setup; printf 'old zim' >"$ARK_ZIM_DIR/$NAME"; publish "newer zim"
  run
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ "$(cat "$ARK_ZIM_DIR/$NAME")" = "newer zim" ] || fail "zim not replaced" || return 1
}

test_names_are_read_from_the_env_file() {
  setup; publish "new zim"; unset ARK_ZIMS
  printf 'ARK_ZIMS="%s"\n' "$NAME" >"$TMP/env"; export ARK_ENV_FILE="$TMP/env"
  run
  [ "$RC" -eq 0 ] || fail "expected exit 0, got $RC" || return 1
  [ -f "$ARK_ZIM_DIR/$NAME" ] || fail "zim from .env not installed" || return 1
}

failed=0
for t in $(declare -F | awk '{print $3}' | grep '^test_'); do
  if "$t"; then echo "PASS $t"; else echo "FAIL $t"; failed=$((failed + 1)); fi
  rm -rf "$TMP"
done
[ "$failed" -eq 0 ] || { echo "$failed test(s) failed" >&2; exit 1; }
echo "all passed"
