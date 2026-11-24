#!/usr/bin/env bash
# One-time (and safely re-runnable) setup of the HomeServer deploy host. Run as root on Debian/Ubuntu:
#   sudo bash deploy/bootstrap.sh
# It creates the non-root runner user, clones the repo, creates .env (only if missing), installs and
# registers the GitHub Actions self-hosted runner, and enables the nightly backup timer.
#
# Env overrides:
#   DEPLOY_DIR   /opt/homeserver              where the repo is checked out
#   BACKUP_DIR   /opt/homeserver-backups      where backups are written
#   RUNNER_USER  homeserver-runner            unprivileged user that runs deploys and the runner
#   REPO_URL     git@github.com:Hebbe1234/HomeServer.git   clone URL (SSH + deploy key; the repo is private)
#   RUNNER_URL   https://github.com/Hebbe1234/HomeServer   URL the runner registers against
#   RUNNER_DIR   /home/$RUNNER_USER/actions-runner
#   RUNNER_TOKEN registration token; if unset it is read silently from the terminal (only when needed)
#   DRY_RUN=1    print what would be done, change nothing
#   BOOTSTRAP_ASSUME_YES=1  do not wait for Enter at the .env pause (it still prints a warning)
# Test hooks: BOOTSTRAP_EUID (overrides the root check), BOOTSTRAP_TTY (treat stdin as a terminal),
# RUNNER_HOME, SYSTEMD_DIR, SNAP_ROOT (stands in for /snap).
#
# The registration token is passed to config.sh through the ACTIONS_RUNNER_INPUT_TOKEN environment
# variable, not as an argument, so it does not show up in `ps`; it is never echoed or logged.
set -euo pipefail

DEPLOY_DIR=${DEPLOY_DIR:-/opt/homeserver}
BACKUP_DIR=${BACKUP_DIR:-/opt/homeserver-backups}
RUNNER_USER=${RUNNER_USER:-homeserver-runner}
REPO_URL=${REPO_URL:-git@github.com:Hebbe1234/HomeServer.git}
RUNNER_URL=${RUNNER_URL:-https://github.com/Hebbe1234/HomeServer}
RUNNER_HOME=${RUNNER_HOME:-/home/$RUNNER_USER}
RUNNER_DIR=${RUNNER_DIR:-$RUNNER_HOME/actions-runner}
SYSTEMD_DIR=${SYSTEMD_DIR:-/etc/systemd/system}
DRY_RUN=${DRY_RUN:-}
DL_TMP=""
ENV_CREATED=""
export GIT_TERMINAL_PROMPT=0 # never hang on a credential prompt; fail and print the deploy-key help

# Pinned runner release (github.com/actions/runner, v2.338.2). Hashes are from the release notes.
RUNNER_VERSION="2.338.2"
RUNNER_SHA256_X64="baebf204307bac6193480852732f0aba2ae97b6c5597c244f4d5558390147c40"
RUNNER_SHA256_ARM64="670adb2f268fe21dcbb58b3db0e0aa9d5b3bddfe2c651481336e561ff86de945"

die() { echo "bootstrap: $*" >&2; exit 1; }
say() { echo "==> $*"; }
# act DESCRIPTION COMMAND...: run the command, or only print it under DRY_RUN.
act() {
  local desc=$1
  shift
  if [ -n "$DRY_RUN" ]; then
    echo "[dry-run] $desc"
  else
    "$@"
  fi
}
as_runner() { runuser -u "$RUNNER_USER" -- "$@"; }

check_prereqs() {
  [ "${BOOTSTRAP_EUID:-$EUID}" -eq 0 ] || die "must run as root (try: sudo bash $0)"
  command -v docker >/dev/null 2>&1 || die "docker not found. Install Docker first (https://docs.docker.com/engine/install/), then re-run."
  # Snap Docker has no docker.service (the backup unit requires it) and its confinement blocks builds
  # from /opt. Snap commands are symlinks (/snap/bin/docker -> /usr/bin/snap), so check the command path
  # as found, where it resolves to, and whether it resolves to the snap launcher.
  local dpath dreal snaproot=${SNAP_ROOT:-/snap} # SNAP_ROOT is a test hook
  dpath=$(command -v docker)
  dreal=$(readlink -f "$dpath")
  if [[ $dpath == "$snaproot"/* || $dreal == "$snaproot"/* || ${dreal##*/} == snap ]]; then
    die "docker is installed as a snap, which is not supported here. Remove it (snap remove docker) and install Docker Engine from https://docs.docker.com/engine/install/ with apt, then re-run."
  fi
  docker compose version >/dev/null 2>&1 || die "the docker compose plugin is missing. Install docker-compose-plugin, then re-run."
  local c
  for c in git curl tar openssl systemctl runuser; do
    command -v "$c" >/dev/null 2>&1 || die "required command not found: $c"
  done
  command -v ssh-keygen >/dev/null 2>&1 || die "required command not found: ssh-keygen (install the openssh-client package)"
}

create_user() {
  if id -u "$RUNNER_USER" >/dev/null 2>&1; then
    say "user $RUNNER_USER exists"
  else
    act "create system user $RUNNER_USER" useradd --system --create-home --home-dir "$RUNNER_HOME" --shell /bin/bash "$RUNNER_USER"
  fi
  getent group docker >/dev/null 2>&1 || die "group docker does not exist; is Docker installed?"
  act "add $RUNNER_USER to group docker" usermod -aG docker "$RUNNER_USER"
  if [ -n "$DRY_RUN" ]; then
    echo "[dry-run] verify 'docker compose version' works as $RUNNER_USER"
  else
    as_runner docker compose version >/dev/null 2>&1 ||
      die "'docker compose version' fails as $RUNNER_USER (is the docker group applied and the compose plugin installed for all users?). Fix that, then re-run."
  fi
}

# Deploy key for cloning the private repo over SSH. Only the PUBLIC key is ever printed.
# github.com's published ed25519 host key is pinned below (no trust on first use). Source:
# https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
# If GitHub ever rotates it, update both constants from that page.
GITHUB_HOSTKEY="AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
GITHUB_HOSTKEY_FP="SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU"

# Fingerprint (SHA256:<base64, unpadded>) of a base64 public key blob.
hostkey_fingerprint() {
  printf 'SHA256:%s' "$(printf '%s' "$1" | openssl base64 -d -A | openssl dgst -sha256 -binary | openssl base64 -A | tr -d '=')"
}

setup_deploy_key() {
  case "$REPO_URL" in git@* | ssh://*) ;; *) return 0 ;; esac
  local ssh_dir="$RUNNER_HOME/.ssh" key
  key="$ssh_dir/id_ed25519"
  if [ -n "$DRY_RUN" ]; then
    echo "[dry-run] generate ed25519 deploy key $key if missing; add the pinned github.com host key to known_hosts"
    return 0
  fi
  mkdir -p "$ssh_dir"
  chmod 700 "$ssh_dir"
  chown "$RUNNER_USER:$RUNNER_USER" "$ssh_dir"
  if [ ! -e "$key" ]; then
    as_runner ssh-keygen -q -t ed25519 -N "" -C "homeserver-deploy@$(hostname)" -f "$key"
    say "generated deploy key $key"
  fi
  if ! grep -qs '^github\.com ' "$ssh_dir/known_hosts"; then
    [ "$(hostkey_fingerprint "$GITHUB_HOSTKEY")" = "$GITHUB_HOSTKEY_FP" ] ||
      die "pinned github.com host key does not match its fingerprint; refusing to trust it"
    echo "github.com ssh-ed25519 $GITHUB_HOSTKEY" >>"$ssh_dir/known_hosts"
    chown "$RUNNER_USER:$RUNNER_USER" "$ssh_dir/known_hosts"
  fi
}

print_key_instructions() {
  {
    echo
    echo "Could not clone $REPO_URL. The repository is private, so the server needs a read-only deploy key:"
    echo "  1. Copy this PUBLIC key:"
    echo
    sed 's/^/       /' "$RUNNER_HOME/.ssh/id_ed25519.pub" 2>/dev/null || echo "       (no key found; set REPO_URL to an SSH URL so one is generated)"
    echo
    echo "  2. On GitHub: repo Settings -> Deploy keys -> Add deploy key, paste it, leave 'Allow write access' OFF."
    echo "  3. Re-run: sudo bash $0"
    echo "(Nothing was left behind; the re-run is safe.)"
  } >&2
}

clone_repo() {
  if [ -d "$DEPLOY_DIR/.git" ]; then
    act "git fetch in $DEPLOY_DIR" as_runner git -C "$DEPLOY_DIR" fetch --prune origin
    return 0
  fi
  if [ -n "$DRY_RUN" ]; then
    echo "[dry-run] clone $REPO_URL into $DEPLOY_DIR (owned by $RUNNER_USER)"
    return 0
  fi
  local created=0
  if [ -e "$DEPLOY_DIR" ]; then
    [ -z "$(ls -A "$DEPLOY_DIR")" ] || die "$DEPLOY_DIR exists, is not empty and is not a git checkout"
  else
    mkdir -p "$DEPLOY_DIR"
    created=1
  fi
  chown "$RUNNER_USER:$RUNNER_USER" "$DEPLOY_DIR"
  if ! as_runner git clone "$REPO_URL" "$DEPLOY_DIR"; then
    [ "$created" -eq 0 ] || rm -rf "$DEPLOY_DIR"
    print_key_instructions
    exit 1
  fi
}

create_env() {
  local env="$DEPLOY_DIR/.env" pw
  if [ -e "$env" ]; then
    say ".env exists, left untouched"
    return 0
  fi
  if [ -n "$DRY_RUN" ]; then
    echo "[dry-run] create $env from .env.example with a random database password (mode 0600)"
    return 0
  fi
  pw=$(openssl rand -hex 16)
  (umask 077 && sed "s/change-me/$pw/" "$DEPLOY_DIR/.env.example" >"$env.tmp")
  chown "$RUNNER_USER:$RUNNER_USER" "$env.tmp"
  chmod 0600 "$env.tmp"
  mv "$env.tmp" "$env"
  ENV_CREATED=1
  say "created $env with a generated database password (not shown)"
}

register_runner() {
  local arch sha want tmp tgz url
  case "$(uname -m)" in
    x86_64) arch=x64 want=$RUNNER_SHA256_X64 ;;
    aarch64) arch=arm64 want=$RUNNER_SHA256_ARM64 ;;
    *) die "unsupported architecture: $(uname -m) (supported: x86_64, aarch64)" ;;
  esac
  if [ -n "$DRY_RUN" ]; then
    echo "[dry-run] download actions-runner-linux-$arch-$RUNNER_VERSION.tar.gz, verify sha256, extract to $RUNNER_DIR"
    echo "[dry-run] run bin/installdependencies.sh as root"
    echo "[dry-run] read the registration token silently (or from RUNNER_TOKEN), run config.sh --unattended --labels homeserver"
    return 0
  fi
  local token=${RUNNER_TOKEN:-}
  if [ -z "$token" ]; then
    read -rs -p "Runner registration token (input hidden): " token || true
    echo >&2
  fi
  [ -n "$token" ] || die "no registration token given"

  tmp=$(mktemp -d)
  DL_TMP=$tmp
  trap 'rm -rf "$DL_TMP"' EXIT
  tgz="$tmp/runner.tar.gz"
  url="https://github.com/actions/runner/releases/download/v$RUNNER_VERSION/actions-runner-linux-$arch-$RUNNER_VERSION.tar.gz"
  say "downloading runner $RUNNER_VERSION ($arch)"
  curl -fsSL --proto '=https' --retry 3 -o "$tgz" "$url"
  sha=$(sha256sum "$tgz" | cut -d' ' -f1)
  [ "$sha" = "$want" ] || die "runner checksum mismatch (expected $want, got $sha); aborting"

  mkdir -p "$RUNNER_DIR"
  tar xzf "$tgz" -C "$RUNNER_DIR"
  chown -R "$RUNNER_USER:$RUNNER_USER" "$RUNNER_DIR"
  # System libraries the runner needs (libicu etc.); must run as root, before config.sh checks for them.
  (cd "$RUNNER_DIR" && DEBIAN_FRONTEND=noninteractive ./bin/installdependencies.sh)
  # config.sh output is shown (it explains failures); the runner never prints the token itself.
  if ! (cd "$RUNNER_DIR" && ACTIONS_RUNNER_INPUT_TOKEN=$token as_runner ./config.sh --unattended --url "$RUNNER_URL" \
    --labels homeserver --name "$(hostname)-homeserver" --replace); then
    token=""
    die "runner registration failed: the token may have expired (valid ~1h) or dependencies are missing; see output above"
  fi
  token=""
  unset RUNNER_TOKEN
}

# The service is checked separately from registration so a re-run converges after an interrupted run.
# svc.sh install fails if the unit already exists, so it only runs when .service is absent.
ensure_runner_service() {
  if [ -n "$DRY_RUN" ]; then
    echo "[dry-run] svc.sh install $RUNNER_USER (if not installed) and svc.sh start"
    return 0
  fi
  cd "$RUNNER_DIR"
  [ -f .service ] || ./svc.sh install "$RUNNER_USER"
  ./svc.sh start # idempotent; (svc.sh status only reports whether the unit exists, so it cannot gate this)
}

# The runner starts picking up queued Deploy jobs the moment it is installed, and compose reads .env
# only when it brings the stack up. So the owner must have fixed .env BEFORE the runner exists.
pause_for_env() {
  [ ! -e "$RUNNER_DIR/.runner" ] || return 0 # already registered: an earlier run paused here
  cat <<MSG

Before the runner is installed, edit $DEPLOY_DIR/.env now (in another terminal):
  - HOMESERVER_HOST      this server's LAN IP (the default 127.0.0.1 is not reachable from the LAN)
  - HOMESERVER_HOME_LAT / HOMESERVER_HOME_LON   your coordinates
The runner deploys any queued Deploy run as soon as it starts, using whatever .env holds then.
MSG
  if [ -n "$DRY_RUN" ]; then
    echo "[dry-run] pause here until Enter is pressed (interactive terminal only)"
    return 0
  fi
  if [ -n "${BOOTSTRAP_ASSUME_YES:-}" ]; then
    echo "WARNING: BOOTSTRAP_ASSUME_YES is set; continuing without waiting. If $DEPLOY_DIR/.env still has placeholder values, a queued deploy will use them." >&2
  elif [ -n "${BOOTSTRAP_TTY:-}" ] || [ -t 0 ]; then
    read -r -p "Press Enter when .env is ready (Ctrl-C to stop; the re-run is safe): " _ ||
      die "no answer at the .env pause; stopped before installing the runner (re-run when .env is ready)"
  else
    echo "WARNING: stdin is not a terminal, so bootstrap cannot wait for you to edit .env. Continuing; if .env still has placeholder values, a queued deploy will use them." >&2
  fi
}

install_runner() {
  if [ -e "$RUNNER_DIR/.runner" ]; then
    say "runner already registered in $RUNNER_DIR, skipping registration"
  else
    register_runner
  fi
  ensure_runner_service
}

install_backup() {
  act "create $BACKUP_DIR (0755, dumps inside are 0600; $RUNNER_USER)" mkdir -p "$BACKUP_DIR"
  if [ -z "$DRY_RUN" ]; then
    chown "$RUNNER_USER:$RUNNER_USER" "$BACKUP_DIR"
    chmod 0755 "$BACKUP_DIR" # listable for the app's backup check; the dumps are 0600
  fi
  act "install backup units into $SYSTEMD_DIR" cp "$DEPLOY_DIR/deploy/homeserver-backup.service" "$DEPLOY_DIR/deploy/homeserver-backup-failed.service" "$DEPLOY_DIR/deploy/homeserver-backup.timer" "$SYSTEMD_DIR/"
  act "systemctl daemon-reload" systemctl daemon-reload
  act "enable homeserver-backup.timer" systemctl enable --now homeserver-backup.timer
}

summary() {
  local pwnote=""
  [ -z "$ENV_CREATED" ] || pwnote=" The database password was generated."
  cat <<MSG

Bootstrap finished. Next steps:
  1. .env changes (HOMESERVER_HOST, HOMESERVER_HOME_LAT / HOMESERVER_HOME_LON) only take effect when
     the stack is brought up again: cd $DEPLOY_DIR && sudo -u $RUNNER_USER docker compose up -d$pwnote
  2. The first deploy happens on the next merge to master. A Deploy job may already be queued waiting
     for this runner. To deploy by hand:
       sudo -u $RUNNER_USER bash $DEPLOY_DIR/deploy/deploy.sh <commit-sha>
  3. Backups run nightly (homeserver-backup.timer); check with: systemctl list-timers homeserver-backup.timer
MSG
}

main() {
  check_prereqs
  create_user
  setup_deploy_key
  clone_repo
  create_env
  pause_for_env
  install_runner
  install_backup
  summary
}
main "$@"
