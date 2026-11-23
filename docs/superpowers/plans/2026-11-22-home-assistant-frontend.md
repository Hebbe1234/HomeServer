# Home Assistant Frontend Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Home Assistant runs in the compose stack and shows HomeServer's data on a repo-defined dashboard for the home tablets, starting with a weather tile that visibly flags stale data.

**Architecture:** HA is a display only; HomeServer stays the hub. HA reads the REST API over the compose network (`http://app:8000`) with RESTful sensors defined in a repo-owned HA "package". The dashboard is a YAML-mode dashboard in the repo. HA's own state (onboarding, users, entity registry) lives in a named volume; repo files are mounted read-only on top of it, so config changes ship by deploy + HA restart.

**Tech Stack:** Home Assistant container (pinned release), HA YAML packages + RESTful sensors + template sensors, Docker Compose, pytest + pyyaml + jinja2 for config tests, `hass --script check_config` in CI.

**Spec:** `docs/superpowers/specs/2026-11-22-homeserver-design.md` (sections Goals, Anti-goals, "Home Assistant reads the REST API ... dashboards are stored in the repo as YAML"). No separate HA spec: the owner opted out of the design Q&A, so the calls below are mine and marked "my call".

**Covers issue:** #6. One branch and one PR per task; tests first.

## Global Constraints

- HA image pinned to an exact release tag (`YYYY.M.P`), never `stable`/`latest`; multi-arch (home server may be arm64).
- HA reaches the app only via `http://app:8000`; no new app endpoints and no app code changes in this plan.
- Anti-goal from the spec: stale data must never look fresh. `CurrentWeather.stale` and `as_of` must reach the dashboard.
- No secrets in the repo. HA long-lived tokens and users exist only in the `ha_config` volume.
- Dashboards are YAML-mode (edit in the repo, not the HA UI).
- Port mapping follows the existing pattern: `"${HA_HOST:-127.0.0.1}:${HA_PORT:-8123}:8123"`; the server's `.env` sets `HA_HOST` to the LAN address so tablets can reach it.
- Existing deploy (`deploy/deploy.sh`) must keep working unchanged: new env vars have defaults; `.env.example` documents them.
- CI jobs `lint`, `typecheck`, `test`, `compose-smoke` stay green; new checks are added to existing jobs where possible.

## Review Focus

- App returns 404 (`no weather data yet`) or is down: sensors go `unavailable` and the tile says "no data", never `0 °C`.
- `stale: true`: dashboard shows a visible "old data, as of <time>" banner and the value is marked stale.
- Unknown `weather_code` (not in the WMO table): condition reads `Unknown`, no template error in the HA log.
- HA container restart/redeploy: onboarding, users and entity registry survive (volume), and edited repo YAML takes effect after restart.
- `app` rejected by host allow-listing (issue #39): the HA sensor would silently go unavailable. If #39 has landed, `app` must be on the allowed list.

## File Structure

```
homeassistant/configuration.yaml           HA root config: default_config, packages, YAML dashboards
homeassistant/packages/homeserver.yaml     RESTful sensor + template sensors/binary_sensor for weather
homeassistant/dashboards/home.yaml         tablet dashboard (weather tile + stale banner)
compose.yaml                               (modify) add `homeassistant` service + `ha_config` volume
.env.example                               (modify) HA_HOST, HA_PORT, HA_IMAGE_TAG (default pinned), TZ
tests/homeassistant/test_config.py         YAML contract + template tests (no HA needed)
tests/homeassistant/conftest.py            loaders: load_package(), load_dashboard()
.github/workflows/ci.yml                   (modify) check_config step; extend compose-smoke
docs/home-assistant.md                     runbook: onboarding, tablet kiosk setup, adding a tile
README.md                                  (modify) link to runbook
```

### Task 1: HA config files with contract tests

**Files:**
- Create: `homeassistant/configuration.yaml`, `homeassistant/packages/homeserver.yaml`, `homeassistant/dashboards/home.yaml`
- Create: `tests/homeassistant/conftest.py`, `tests/homeassistant/test_config.py`
- Modify: `.github/workflows/ci.yml` (the `test` job's pytest run needs `jinja2` + `pyyaml`; add them as dev dependencies in `pyproject.toml` and refresh `uv.lock`)

**Interfaces:**
- Consumes: `homeserver.api.weather.CurrentWeather` (fields `temperature_c: float`, `wind_kmh: float`, `weather_code: int`, `as_of: datetime`, `stale: bool`), endpoint `GET /weather/current`.
- Produces: HA entities `sensor.homeserver_weather_temperature` (°C), `sensor.homeserver_weather_wind` (km/h), `sensor.homeserver_weather_condition` (text), `sensor.homeserver_weather_as_of` (timestamp), `binary_sensor.homeserver_weather_stale`. Task 2 mounts the files; Task 3 asserts these entity ids exist.

- [ ] **Step 1: Write failing tests in `tests/homeassistant/test_config.py`**
  - `test_package_resource_points_at_app_service`: the RESTful sensor resource equals `http://app:8000/weather/current`.
  - `test_every_json_field_used_exists_in_api_model`: every `value_json.<name>` in the package is in `CurrentWeather.model_fields` (guards API/HA drift).
  - `test_condition_template_maps_known_codes`: render the condition template with jinja2 for codes `0 -> Clear`, `3 -> Cloudy`, `45 -> Fog`, `61 -> Rain`, `71 -> Snow`, `95 -> Thunderstorm`.
  - `test_condition_template_unknown_code_is_unknown`: code `999` renders `Unknown` (Review Focus 3).
  - `test_sensors_unavailable_when_app_has_no_data`: the sensors' `availability` template renders false when the rest sensor state is `unavailable` or `unknown` (Review Focus 1).
  - `test_dashboard_has_stale_banner`: dashboard contains a `conditional` card whose condition is `binary_sensor.homeserver_weather_stale` == `on` and whose content mentions the `as_of` sensor (Review Focus 2).
  - `test_dashboard_entities_are_defined_by_the_package`: every entity id referenced in the dashboard is produced by the package.
  - `test_configuration_registers_yaml_dashboard`: `configuration.yaml` declares a YAML-mode dashboard with `filename: dashboards/home.yaml` and loads `packages`.
- [ ] **Step 2: Run to verify failure:** `uv run pytest tests/homeassistant -v` → fails (files missing).
- [ ] **Step 3: Implement the three YAML files.** RESTful sensor: `scan_interval: 300` (my call; the app fetches weather less often than that, so this is cheap), `timeout: 10`, attributes via `json_attributes`; template sensors derive temperature, wind, condition (WMO code → text via an inline dict with `Unknown` default), `as_of` (device_class `timestamp`), and the stale binary_sensor. Every template sensor has an `availability` template tied to the rest sensor. Dashboard: one view, `type: sections` or `panel`, large tiles for temperature/condition/wind, and the stale banner as a `conditional` card. Use `state_color` so stale value tiles render in the warning colour.
- [ ] **Step 4: Run to verify pass:** `uv run pytest tests/homeassistant -v` → all pass.
- [ ] **Step 5: Commit** `feat(ha): weather sensors and dashboard config (#6)`.

### Task 2: Compose service and HA config validation in CI

**Files:**
- Modify: `compose.yaml`, `.env.example`, `.github/workflows/ci.yml`
- Test: `tests/homeassistant/test_compose.py`

**Interfaces:**
- Consumes: files from Task 1 at `homeassistant/...`.
- Produces: service name `homeassistant`, volume `ha_config`, published `8123`; env vars `HA_HOST`, `HA_PORT`, `HA_IMAGE_TAG`, `TZ`. Task 3 relies on port 8123 and the service name.

- [ ] **Step 1: Write failing tests in `tests/homeassistant/test_compose.py`** (parse `compose.yaml` with pyyaml):
  - `test_homeassistant_service_exists_with_pinned_image`: image is `ghcr.io/home-assistant/home-assistant:${HA_IMAGE_TAG:-<exact tag>}` and the default is not `stable`/`latest`.
  - `test_config_files_mounted_read_only_over_volume`: `ha_config:/config` plus read-only binds for `configuration.yaml`, `packages`, `dashboards`.
  - `test_port_defaults_to_loopback`: port string is `"${HA_HOST:-127.0.0.1}:${HA_PORT:-8123}:8123"`.
  - `test_ha_waits_for_app_healthy`: `depends_on.app.condition == service_healthy`.
  - `test_ha_has_healthcheck_and_log_rotation`: healthcheck present with `start_period` ≥ 120s (first boot is slow); logging block matches the other services.
  - `test_env_example_documents_ha_vars`.
  - `test_app_host_allowed_if_allowlist_exists`: if `Settings` has a host allow-list (issue #39), the default includes `app`; otherwise skip with a message naming #39 (Review Focus 5).
- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Add the `homeassistant` service and `ha_config` volume to `compose.yaml`, document vars in `.env.example`.** Pick the pinned tag by checking the current stable HA release at implementation time and record it. Healthcheck: HA's own `GET http://127.0.0.1:8123/manifest.json` via Python (the image has no curl guarantee). My call: HA is in `compose up --wait`, so an unhealthy HA fails the deploy and triggers rollback; the deploy plan's `--wait-timeout 300` covers first boot. If this proves too strict in practice, drop HA from the health gate in a follow-up.
- [ ] **Step 4: Add a CI step to the `test` or `docker` job:** `docker run --rm -v "$PWD/homeassistant:/config:ro" ghcr.io/home-assistant/home-assistant:<tag> python -m homeassistant --script check_config -c /config` and assert exit code 0. (If the config dir must be writable for check_config, copy to a temp dir first.) Prove it fails by running it once against a deliberately broken `configuration.yaml` before restoring it.
- [ ] **Step 5: Run tests and push for CI to run compose + check_config** (Docker is not available on the dev host; the config check and compose run in CI only).
- [ ] **Step 6: Commit** `feat(ha): add Home Assistant to the compose stack (#6)`.

### Task 3: End-to-end smoke in `compose-smoke`

**Files:**
- Modify: `.github/workflows/ci.yml` (`compose-smoke` job)
- Create: `tests/homeassistant/smoke.sh` (called by the workflow; shellcheck-clean, added to the `shell` job's shellcheck list)

**Interfaces:**
- Consumes: service `homeassistant` on `127.0.0.1:8123`; entity ids from Task 1.
- Produces: a CI step "HA serves the weather sensors".

- [ ] **Step 1: Write `tests/homeassistant/smoke.sh`** (`set -euo pipefail`): wait for `http://127.0.0.1:8123/manifest.json` (≤ 180 s), complete onboarding through the HA REST onboarding endpoints with a throwaway user (`POST /api/onboarding/users`, exchange the auth code at `/auth/token`), then `GET /api/states/<entity>` for all five entity ids from Task 1 and fail if any returns 404. State value may be `unavailable` (no weather fetched yet in CI), so assert **existence**, not value. Also assert the dashboard registers: `GET /api/lovelace/dashboards` (websocket-only on some versions; if so, fall back to checking HA log for the dashboard load without errors via `docker compose logs homeassistant | grep -qi "error.*lovelace" && exit 1`).
- [ ] **Step 2: Run `shellcheck`** locally via `uvx --from shellcheck-py==0.11.0.1 shellcheck -x tests/homeassistant/smoke.sh` → clean.
- [ ] **Step 3: Wire into `compose-smoke`** after "MCP initialize returns 200"; extend the `docker compose logs` failure dump (already `docker compose logs`, now includes HA).
- [ ] **Step 4: Push and watch CI.** Expect the onboarding handshake to be the fiddly part; if it cannot be made reliable, fall back to asserting `manifest.json` + `check_config` only and record the gap as an issue rather than shipping a flaky job.
- [ ] **Step 5: Commit** `test(ha): compose smoke checks Home Assistant sensors (#6)`.

### Task 4: Runbook and tablet setup

**Files:**
- Create: `docs/home-assistant.md`
- Modify: `README.md`, `deploy/README.md` (link and the new env vars; `.env` on the server needs `HA_HOST`)
- Test: `tests/homeassistant/test_docs.py`

- [ ] **Step 1: Failing test `test_runbook_covers_required_topics`:** `docs/home-assistant.md` mentions each of `HA_HOST`, `onboarding`, `ha_config`, `restart`, `stale`, `kiosk`; README links to it.
- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Write the runbook:** one-time onboarding (create the HA user, set home location/timezone), where to open the dashboard on a tablet (`http://<server-lan-ip>:8123/dashboard-homeserver`), recommended tablet kiosk setup (HA Companion app or browser kiosk mode; my call, owner to choose later), how to add a tile (add sensor to the package, add card to the dashboard, add test, `docker compose restart homeassistant`), what "stale" looks like on screen and what to do, state backup note (`ha_config` is **not** covered by `deploy/backup.sh`; onboarding is cheap to redo, so this is an accepted gap tracked in a follow-up issue).
- [ ] **Step 4: Run tests → pass. Step 5: Commit** `docs(ha): Home Assistant runbook (#6)`.

## Follow-up issues to open (not in this plan)

1. Todoist/Calendar tiles: RESTful sensors fit scalars; lists (tasks, events) hit HA's 255-character state limit and need attributes + a markdown/custom card, or a custom integration. Decide in the Todoist plan (#7); this plan's package/dashboard structure supports either.
2. Back up `ha_config` alongside the Postgres backup.
3. HA auth hardening for LAN exposure (trusted networks vs. per-tablet users).
4. Move `HA_IMAGE_TAG` bumps to a Renovate/Dependabot rule so the pin does not rot.

## Self-review

- **Spec coverage:** "Home Assistant shows the data on tablets" (Tasks 1-4), "dashboards stored in the repo as YAML" (Task 1), "whole stack from one `docker compose up`" (Task 2), stale-data anti-goal (Task 1 banner + Review Focus 2), "HA integration method left to the builder" (decided: RESTful sensors, lists deferred). Gap noted: none in scope.
- **Review Focus coverage:** 1 → `test_sensors_unavailable_when_app_has_no_data`; 2 → `test_dashboard_has_stale_banner`; 3 → `test_condition_template_unknown_code_is_unknown`; 4 → volume + read-only mounts in Task 2 tests and runbook restart step; 5 → Task 2 step 3 must check `src/homeserver/core/config.py` for the #39 allow-list and add `app`; if #39 has not landed, note it in the PR.
- **Type consistency:** entity ids and field names are defined once in Task 1's Interfaces and reused in Task 3.
