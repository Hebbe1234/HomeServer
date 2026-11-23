# Home Assistant runbook

Home Assistant (HA) is display only: it reads the HomeServer REST API and shows the data on the
tablets. The config (sensors package, dashboard) lives in `homeassistant/` in this repo; HA's own
state (users, onboarding, entity registry) lives in the `ha_config` Docker volume.

## One-time onboarding

1. In the server `.env`, set `HA_HOST` to the server's LAN IP (for example `192.168.1.50`), not
   `0.0.0.0`. The default `127.0.0.1` is loopback only. Optionally set `HA_PORT` (default `8123`).
2. Deploy (merge to `master`, or run `deploy/deploy.sh` by hand) so the `homeassistant` service
   starts with the new address.
3. Open `http://<server-lan-ip>:8123` in a browser on the LAN and finish the HA onboarding
   wizard: create the HA user (use a strong password), set the home location and the time zone.
4. Open `http://<server-lan-ip>:8123/dashboard-homeserver` and check that the weather tiles
   show values.

## Tablets

Use the tablet URL `http://<server-lan-ip>:8123/dashboard-homeserver`.

Kiosk options:

- Home Assistant Companion app: add the server, open the dashboard, enable kiosk/fullscreen in
  the app settings.
- A browser in kiosk mode (for example Chrome/Fully Kiosk pinned to the URL above) logged in as
  the HA user.

## Add a tile

1. Add the sensor to the package `homeassistant/packages/homeserver.yaml` (a RESTful sensor on
   the HomeServer API).
2. Add a card for it to `homeassistant/dashboards/home.yaml`.
3. Update the tests in `tests/homeassistant/` and run them.
4. Deploy, or on the server run `docker compose restart homeassistant` to reload the config.

## Stale data

When a source has not updated within its allowed age, the API reports `stale: true` and the
dashboard shows a banner such as "Weather: old data, as of HH:MM". What to do:

1. Check `source_status` (MCP) or `GET /sources` for the last error.
2. Check the app logs: `docker compose logs app`.
3. If the source API is simply down, wait; the banner clears on the next successful fetch.

## Backups

`deploy/backup.sh` archives `ha_config` (onboarding, users, entity registry) next to the Postgres dump as
`/opt/homeserver-backups/homeassistant-<timestamp>.tar.gz` (same retention, #66). The repo-owned config
(`configuration.yaml`, `packages`, `dashboards`), the recorder database and logs are not included: the first
three are in git and the history lives in the hub.

Restore (stop HA first; run as `sudo -u homeserver-runner` in `/opt/homeserver`):

```sh
docker compose stop homeassistant
docker compose run --rm --no-deps -T --entrypoint sh homeassistant -c 'cd /config && tar -xzf -' < /opt/homeserver-backups/<homeassistant-file>
docker compose start homeassistant
```
