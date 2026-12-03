#!/usr/bin/env bash
# Opt-in installer for the hub login banner. Run with sudo.
#   install-hub-motd.sh            install /etc/update-motd.d/50-hub (idempotent)
#   install-hub-motd.sh --uninstall remove it (idempotent)
# Env: MOTD_DIR (default /etc/update-motd.d).
set -euo pipefail

MOTD_DIR=${MOTD_DIR:-/etc/update-motd.d}
TARGET="$MOTD_DIR/50-hub"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/hub-motd.sh"

case "${1:-}" in
  "")
    mkdir -p "$MOTD_DIR"
    install -m 0755 "$SRC" "$TARGET"
    echo "installed $TARGET"
    ;;
  --uninstall)
    rm -f "$TARGET"
    echo "removed $TARGET"
    ;;
  *)
    echo "usage: $0 [--uninstall]" >&2
    exit 2
    ;;
esac
