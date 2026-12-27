#!/usr/bin/env bash
# Rebuild the impact map (docs/impact-map.md) and audit it against the full run: impact-map-build.sh
# Runs the full suite with coverage contexts, writes the new map atomically (temp file, then rename;
# a failed rebuild keeps the old map), then compares the failing tests with what the OLD map selected
# for each commit merged since the last build. Failing test files that were not selected are appended
# to $STATE_DIR/impact-misses.jsonl (commit, test, reason); every build adds a line to impact-runs.jsonl
# for `hub impacted --stats`.
# Overrides (tests): REPO, STATE_DIR, PY, RUN_CMD (full run; writes $WORK/test.log), COVERAGE_CMD
# (must leave $WORK/cov.json).
set -uo pipefail

REPO=${REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
STATE_DIR=${STATE_DIR:-$HOME/.local/state/hub-impact}
UV=${UV:-uv}
PY=${PY:-$UV run python}
mkdir -p "$STATE_DIR"
WORK=$(mktemp -d "$STATE_DIR/work.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
export WORK
RUN_CMD=${RUN_CMD:-'COVERAGE_FILE="$WORK/.coverage-map" '"$UV"' run --with pytest-cov pytest -p no:cacheprovider -q -rf --cov=src/homeserver --cov-context=test >"$WORK/test.log" 2>&1'}
COVERAGE_CMD=${COVERAGE_CMD:-'COVERAGE_FILE="$WORK/.coverage-map" '"$UV"' run --with coverage coverage json --show-contexts -o "$WORK/cov.json"'}

cd "$REPO" || exit 1
head=$(git rev-parse HEAD) || exit 1
last=$(cat "$STATE_DIR/last-sha" 2>/dev/null || true)

start=$SECONDS
bash -c "$RUN_CMD" # failing tests are expected data, not an error
full_seconds=$((SECONDS - start))
if ! bash -c "$COVERAGE_CMD" || [ ! -s "$WORK/cov.json" ] || [ ! -f "$WORK/test.log" ]; then
  echo "impact-map-build: no coverage data, keeping the old map" >&2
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
echo "impact-map-build: map updated at $head ($full_seconds s full run)"
