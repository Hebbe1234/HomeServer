#!/usr/bin/env bash
# Self-hosted runner job-started hook (ACTIONS_RUNNER_HOOK_JOB_STARTED). The runner user is in the
# docker group (root-equivalent), so only the Deploy workflow from master of this repo may run on it.
# Exits non-zero (which fails the job before any step runs) for anything else. Fails closed: if the
# GitHub variables are not available in the hook, every job is rejected and the reason is logged.
# Installed (root-owned copy) by deploy/install-runner-hook.sh; do not run from the writable clone.
# Env: ALLOWED_REPO (default Hebbe1234/HomeServer), HOOK_LOG (default /var/log/homeserver-runner-hook.log).
set -u

ALLOWED_REPO=${ALLOWED_REPO:-Hebbe1234/HomeServer}
HOOK_LOG=${HOOK_LOG:-/var/log/homeserver-runner-hook.log}
want_ref="$ALLOWED_REPO/.github/workflows/deploy.yml@refs/heads/master"

# Log only the variables used for the decision (never the whole environment).
log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >>"$HOOK_LOG" 2>/dev/null || true; }

event=${GITHUB_EVENT_NAME:-}
wref=${GITHUB_WORKFLOW_REF:-}

if [ "$event" = workflow_run ] && [ "$wref" = "$want_ref" ]; then
  log "allowed: event=$event workflow_ref=$wref"
  exit 0
fi

log "rejected: GITHUB_EVENT_NAME='$event' GITHUB_WORKFLOW_REF='${wref:-<unset>}' (want workflow_run and '$want_ref')"
echo "runner hook: job rejected: only the Deploy workflow on master may run on this runner" >&2
exit 1
