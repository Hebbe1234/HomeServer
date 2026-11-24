#!/usr/bin/env bash
# Install the runner job-started hook (see runner-job-started.sh) on the server. Run as root, after
# bootstrap.sh has installed the runner service:
#   sudo bash /opt/homeserver/deploy/install-runner-hook.sh
# Copies the hook to a root-owned directory and registers it through a root-owned systemd drop-in
# (not the runner's own .env, which the runner user, and so any workflow, could rewrite), then
# restarts the runner. Safe to re-run. Env: RUNNER_USER, HOOK_LOG, RUNNER_DIR, HOOK_INSTALL_DIR, SYSTEMD_DIR.
set -euo pipefail

RUNNER_USER=${RUNNER_USER:-homeserver-runner}
RUNNER_DIR=${RUNNER_DIR:-/home/$RUNNER_USER/actions-runner}
HOOK_INSTALL_DIR=${HOOK_INSTALL_DIR:-/usr/local/lib/homeserver}
SYSTEMD_DIR=${SYSTEMD_DIR:-/etc/systemd/system}
SRC_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

die() { echo "install-runner-hook: $*" >&2; exit 1; }

[ "${INSTALL_EUID:-$EUID}" -eq 0 ] || die "must run as root (try: sudo bash $0)"
[ -f "$RUNNER_DIR/.service" ] || die "runner service not installed in $RUNNER_DIR (run deploy/bootstrap.sh, or ./svc.sh install $RUNNER_USER there, first)"
unit=$(tr -d '[:space:]' <"$RUNNER_DIR/.service")
[ -n "$unit" ] || die "$RUNNER_DIR/.service is empty"

mkdir -p "$HOOK_INSTALL_DIR"
install -m 0755 "$SRC_DIR/runner-job-started.sh" "$HOOK_INSTALL_DIR/runner-job-started.sh"
[ -n "${INSTALL_SKIP_CHOWN:-}" ] || chown root:root "$HOOK_INSTALL_DIR" "$HOOK_INSTALL_DIR/runner-job-started.sh"

# The hook runs as the runner user, so it needs a log file it can append to.
log=${HOOK_LOG:-/var/log/homeserver-runner-hook.log}
touch "$log"
[ -n "${INSTALL_SKIP_CHOWN:-}" ] || chown "$RUNNER_USER:$RUNNER_USER" "$log"

dropin="$SYSTEMD_DIR/$unit.d"
mkdir -p "$dropin"
printf '[Service]\nEnvironment=ACTIONS_RUNNER_HOOK_JOB_STARTED=%s/runner-job-started.sh\n' "$HOOK_INSTALL_DIR" >"$dropin/job-hook.conf"
chmod 0644 "$dropin/job-hook.conf"

systemctl daemon-reload
systemctl restart "$unit"
echo "Hook installed for $unit. Decisions are logged in $log."
echo "Verify: push a trivial change to master and check that Deploy runs and the log says 'allowed'."
