#!/usr/bin/env bash
# Download the Ark zim files named in ARK_ZIMS and install them only when the sha256 matches.
# Each name (e.g. wikipedia_da_all_maxi_2026-09.zim) is fetched from $ARK_MIRROR/<category>/<name>, where the
# category is the part before the first underscore (wikipedia, wiktionary, ...); "category/name.zim" also works.
# The checksum comes from <url>.sha256 (the Kiwix sidecar file). The download goes to a temporary file in the
# target directory and is renamed into place only after the checksum matches, so a good zim is never
# replaced by a bad one. A zim that is already installed and matches the published checksum is skipped.
# Env: ARK_ZIMS (space separated; read from ARK_ENV_FILE, default ./.env, when unset), ARK_ZIM_DIR
# (default /opt/homeserver-ark), ARK_MIRROR (default https://download.kiwix.org/zim).
# Exit status is non-zero when any file failed.
set -euo pipefail

env_file="${ARK_ENV_FILE:-.env}"
if [ -z "${ARK_ZIMS:-}" ] && [ -f "$env_file" ]; then
  line=$(grep -E '^ARK_ZIMS=' "$env_file" | tail -n 1 || true)
  value="${line#ARK_ZIMS=}"
  value="${value#[\"\']}"
  ARK_ZIMS="${value%[\"\']}"
fi
ARK_ZIMS="${ARK_ZIMS:-wikipedia_da_all_maxi_2026-09.zim wiktionary_da_all_nopic_2026-10.zim}"
dir="${ARK_ZIM_DIR:-/opt/homeserver-ark}"
mirror="${ARK_MIRROR:-https://download.kiwix.org/zim}"
mirror="${mirror%/}"

[ -d "$dir" ] || { echo "ark: zim directory not found: $dir" >&2; exit 1; }

failed=0
for entry in $ARK_ZIMS; do
  name="${entry##*/}"
  case "$name" in
    *.zim) ;;
    *) echo "ark: not a zim file name: $entry" >&2; failed=$((failed + 1)); continue ;;
  esac
  if [[ "$entry" == */* ]]; then category="${entry%/*}"; else category="${name%%_*}"; fi
  url="$mirror/$category/$name"
  dest="$dir/$name"

  expected=$(curl -fsSL "$url.sha256" 2>/dev/null | awk 'NR==1 {print tolower($1)}' || true)
  if ! [[ "$expected" =~ ^[0-9a-f]{64}$ ]]; then
    echo "ark: $name: could not read a sha256 from $url.sha256; keeping what is installed" >&2
    failed=$((failed + 1)); continue
  fi

  if [ -f "$dest" ] && [ "$(sha256sum "$dest" | awk '{print $1}')" = "$expected" ]; then
    echo "ark: $name: already up to date"
    continue
  fi

  tmp=$(mktemp "$dir/.$name.XXXXXX")
  if ! curl -fSL --retry 3 -C - -o "$tmp" "$url"; then
    rm -f "$tmp"
    echo "ark: $name: download failed; keeping the old file" >&2
    failed=$((failed + 1)); continue
  fi
  actual=$(sha256sum "$tmp" | awk '{print $1}')
  if [ "$actual" != "$expected" ]; then
    rm -f "$tmp"
    echo "ark: $name: checksum mismatch (expected $expected, got $actual); keeping the old file" >&2
    failed=$((failed + 1)); continue
  fi
  chmod 644 "$tmp"
  mv -f "$tmp" "$dest"
  echo "ark: $name: installed"
done

[ "$failed" -eq 0 ] || { echo "ark: $failed file(s) failed" >&2; exit 1; }
