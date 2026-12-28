#!/usr/bin/env bash
# Rebuild the impact map (docs/impact-map.md) and audit it against the full run: impact-map-build.sh
# Runs the full suite with coverage contexts, writes the new map atomically (temp file, then rename;
# a failed rebuild keeps the old map), then compares the failing tests with what the OLD map selected
# for each commit merged since the last build. Failing test files that were not selected are appended
# to $STATE_DIR/impact-misses.jsonl (commit, test, reason); every build adds a line to impact-runs.jsonl
# for `hub impacted --stats`.
# The suite runs in batches of test files (BATCH_SIZE) and is resumable: with BUDGET_SECONDS set, no new
# batch starts once that much time is spent, and the next run at the same commit carries on. The map is
# only written when every batch is done, because a partial map would leave tests out.
# Overrides (tests): REPO, STATE_DIR, PY, RUN_CMD (one batch of $BATCH_FILES; writes $WORK/test.log and
# $PART_COV), COVERAGE_CMD (combines $PARTS/cov.* and must leave $WORK/cov.json).
set -uo pipefail

REPO=${REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
STATE_DIR=${STATE_DIR:-$HOME/.local/state/hub-impact}
UV=${UV:-uv}
PY=${PY:-$UV run python}
BATCH_SIZE=${BATCH_SIZE:-20}
BUDGET_SECONDS=${BUDGET_SECONDS:-0} # 0 = no limit
PARTS="$STATE_DIR/parts"
mkdir -p "$STATE_DIR"
WORK=$(mktemp -d "$STATE_DIR/work.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
export WORK PARTS
RUN_CMD=${RUN_CMD:-'COVERAGE_FILE="$PART_COV" '"$UV"' run --with pytest-cov pytest -p no:cacheprovider -q -rf --cov=src/homeserver --cov-context=test $BATCH_FILES >"$WORK/test.log" 2>&1'}
COVERAGE_CMD=${COVERAGE_CMD:-'COVERAGE_FILE="$WORK/.coverage-map" '"$UV"' run --with coverage coverage combine --keep "$PARTS"/cov.* && COVERAGE_FILE="$WORK/.coverage-map" '"$UV"' run --with coverage coverage json --show-contexts -o "$WORK/cov.json"'}

cd "$REPO" || exit 1
head=$(git rev-parse HEAD) || exit 1
last=$(cat "$STATE_DIR/last-sha" 2>/dev/null || true)

[ "$(cat "$PARTS/sha" 2>/dev/null)" = "$head" ] || rm -rf "$PARTS"
mkdir -p "$PARTS"
echo "$head" >"$PARTS/sha"
mapfile -t files < <(git ls-files -- 'tests/test_*.py' 'tests/*/test_*.py')
total=$(((${#files[@]} + BATCH_SIZE - 1) / BATCH_SIZE))

start=$SECONDS
for ((n = 0; n < total; n++)); do
  id=$(printf '%04d' "$n")
  [ -f "$PARTS/log.$id" ] && continue
  if [ "$BUDGET_SECONDS" -gt 0 ] && [ $((SECONDS - start)) -ge "$BUDGET_SECONDS" ]; then
    break
  fi
  batch_start=$SECONDS
  rm -f "$WORK/test.log" "$PARTS/cov.$id"
  # failing tests are expected data, not an error
  BATCH_FILES="${files[*]:n*BATCH_SIZE:BATCH_SIZE}" PART_COV="$PARTS/cov.$id" bash -c "$RUN_CMD"
  if [ ! -f "$PARTS/cov.$id" ] || [ ! -f "$WORK/test.log" ]; then
    echo "impact-map-build: batch $((n + 1)) of $total left no coverage data, retrying next run" >&2
    tail -n 20 "$WORK/test.log" >&2 2>/dev/null
    exit 1
  fi
  echo $((SECONDS - batch_start)) >"$PARTS/seconds.$id"
  mv "$WORK/test.log" "$PARTS/log.$id" # marks the batch done
  echo "impact-map-build: batch $((n + 1)) of $total done in $((SECONDS - batch_start)) s"
done

done_count=$(find "$PARTS" -name 'log.*' | wc -l)
if [ "$done_count" -lt "$total" ]; then
  echo "impact-map-build: $done_count of $total batches done, the next run continues"
  exit 0
fi

cat "$PARTS"/log.* >"$WORK/test.log"
full_seconds=$(cat "$PARTS"/seconds.* | awk '{ s += $1 } END { print s + 0 }')
if ! bash -c "$COVERAGE_CMD" || [ ! -s "$WORK/cov.json" ]; then
  echo "impact-map-build: no coverage data, keeping the old map" >&2
  rm -rf "$PARTS"
  exit 1
fi

# Commits merged since the last build, one line each: sha file file ...
: >"$WORK/commits.txt"
if [ -n "$last" ] && git cat-file -e "$last^{commit}" 2>/dev/null; then
  for sha in $(git rev-list --reverse "$last..$head"); do
    echo "$sha $(git diff-tree --no-commit-id --name-only -r --root "$sha" | tr '\n' ' ')" >>"$WORK/commits.txt"
  done
fi

old_map="$STATE_DIR/map.json"
[ -f "$old_map" ] || old_map=/dev/null
# shellcheck disable=SC2086 # PY is a command with arguments
$PY -m homeserver.impact_tools build-map "$WORK/cov.json" "$STATE_DIR/map.json.new" || {
  echo "impact-map-build: map conversion failed, keeping the old map" >&2
  rm -f "$STATE_DIR/map.json.new"
  exit 1
}
# shellcheck disable=SC2086
$PY -m homeserver.impact_tools audit --state-dir "$STATE_DIR" --old-map "$old_map" \
  --test-log "$WORK/test.log" --full-seconds "$full_seconds" --commits "$WORK/commits.txt" || {
  echo "impact-map-build: audit failed, keeping the old map" >&2
  rm -f "$STATE_DIR/map.json.new"
  exit 1
}
mv -f "$STATE_DIR/map.json.new" "$STATE_DIR/map.json"
echo "$head" >"$STATE_DIR/last-sha"
rm -rf "$PARTS"
echo "impact-map-build: map updated at $head ($full_seconds s full run)"
