# *arr calendar stack (Sonarr, Radarr, Prowlarr)

Optional overlay `compose.arr.yaml` (issue #846). It is not part of the default stack.

## Enable

In `/opt/homeserver/.env` add:

    COMPOSE_FILE=compose.yaml:compose.arr.yaml

Then deploy as usual. All three UIs listen on loopback only: Sonarr 8989, Radarr 7878, Prowlarr 9696. No indexers, lists or API keys are included; adding them is a manual step (issue #953).

## Download client and shared media tree

The overlay also runs qBittorrent (web UI on loopback 8080, peer port 6881). Sonarr, Radarr and qBittorrent all mount `${MEDIA_DIR}` (set it in `/opt/homeserver/.env`, e.g. `/srv/media`) as `/data`, so imports are hardlinks: `/data/downloads`, `/data/movies`, `/data/tv`. Jellyfin (`compose.media.yaml`) mounts the same `MEDIA_DIR` read-write, so a delete in its UI removes the file from disk. The prowlarr container uses public DNS because some Danish ISP resolvers block indexer hosts.

## VPN (PIA via gluetun)

qBittorrent runs inside gluetun's network (kill switch). In `/opt/homeserver/.env` set `PIA_OPENVPN_USER` and `PIA_OPENVPN_PASSWORD` (the OpenVPN username, starts with `p`, and its password from the PIA control panel; not the account login) and optionally `PIA_SERVER_REGIONS` (default `Austria,UK London`: port-forwarding regions whose servers are all reachable from the home network (the Netherlands and most of France were not)). Sonarr/Radarr reach qBittorrent at host `gluetun`, port 8080. The forwarded port is pushed into qBittorrent automatically. Check: `docker exec homeserver-gluetun-1 wget -qO- https://ipinfo.io`. Without the credentials the overlay does not start.

## API keys

Each app generates its own key on first start. It is under Settings > General > Security in the UI, and in `/config/config.xml` inside the container (volumes `sonarrconfig`, `radarrconfig`, `prowlarrconfig`). The hub reads them from `/opt/homeserver/.env`; never commit them:

    HOMESERVER_SONARR_URL=http://host:8989
    HOMESERVER_SONARR_API_KEY=...
    HOMESERVER_RADARR_URL=http://host:7878
    HOMESERVER_RADARR_API_KEY=...

`ArrSource` (name `arr`, every 30 min) reads each configured service. Records: `calendar` per item (`sonarr:<id>`, state `arrived` when `hasFile`, else `upcoming`; window 7 days back to 14 ahead), and one `queue` and one `health` snapshot per service. Once a day (first run, then every 24 h) each service also yields `inventory` records, one per movie (Radarr) or series (Sonarr), id `radarr:<id>` / `sonarr:<id>`: `title`, `size_bytes` (`sizeOnDisk`, for series the sum over episode files), `added`, `tags` (tag ids), and `tmdb_id` / `imdb_id` / `tvdb_id` for joining. No file paths are stored. Without any URL and key the source status reads `unconfigured`; an unreachable service gets a `health` record with state `unreachable` and its error shows in the status, it never fails the run.

## Day line, film night and disk guard

`GET /arr` and the MCP tool `get_arr_shelf` report what landed in the last 24 h (`arrived`), releases in the next 7 days, the download queue size and the disk guard. The Day screen shows "New on your shelf: ..." only when something arrived. The guard fires when the host-metrics disk `HOMESERVER_ARR_MEDIA_PATH` (default `/data`, must be in `HOMESERVER_SERVER_HEALTH_DISK_PATHS`) is at or over `HOMESERVER_ARR_DISK_WARN_PERCENT` (default 85) and carries the runway's days-left estimate. Film night (`GET /film-night`) counts finished Radarr downloads as shelf films (matched to Jellyfin by TMDB id) and ranks cinema films that are also on the shelf first (`on_shelf`).

## Shelf trim

`GET /shelf-trim` and the MCP tool `get_shelf_trim` propose up to 10 titles to remove first (lowest keep score, 0-100, higher means keep; score under 60 only), each with a one-line reason, plus `freed_gb`. Pure scoring in `src/homeserver/shelf_trim.py`. Inputs: arr inventory (size, added, tag ids), Jellyfin plays (`last_played`, `played`; movies only, matched by TMDB id then title, series have no play data), Letterboxd diary rating and watchlist (matched by title). Titles carrying a tag id listed in `HOMESERVER_SHELF_TRIM_PROTECT_TAG_IDS` (comma separated Radarr/Sonarr tag ids, e.g. the id of a `never-trim` tag) are never proposed. Play progress (unfinished 10-90 percent) and Duel rankings have no source in the hub yet: `get_shelf_trim(..., progress=, duel_ranks=)` accepts them as optional per-inventory-key mappings and ignores them when absent. It only proposes; nothing is removed.

## Mark and delete

In the web app, Media → Storage: tick films, series or (after opening a series) single seasons, then "Delete marked" and confirm. The hub matches each Jellyfin title to Radarr/Sonarr by TMDB/TVDB/IMDb id (never by name) and deletes it with its files (`DELETE /api/v3/movie/{id}` or `/series/{id}`, `deleteFiles=true`). Titles that match nothing are reported and stay marked. A deleted series leaves Sonarr, so no new episodes download. A deleted season is first unmonitored in Sonarr (so it is not fetched again), then its episode files are deleted; the series stays and later seasons still download. API: `PUT`/`DELETE /media/marks/{id}`, `POST /media/marks/delete` with `{"items": [{"id": ..., "season": null}], "confirm": true}` (`?season=N` on the mark routes).

## Endpoints the hub uses (Sonarr/Radarr, header `X-Api-Key`)

- `GET /api/v3/calendar?start=&end=` upcoming episodes / releases
- `GET /api/v3/queue` current downloads
- `GET /api/v3/health` health warnings
- `GET /api/v3/movie` (Radarr) and `GET /api/v3/series` (Sonarr), daily, for the inventory
- Rainy-day stockpile writes (Radarr only, off unless `HOMESERVER_RAINY_STOCKPILE_ENABLED=true`; optional `HOMESERVER_RAINY_STOCKPILE_QUALITY_PROFILE_ID` and `HOMESERVER_RAINY_STOCKPILE_ROOT_FOLDER`, else the first of each is used): `GET /api/v3/movie/lookup?term=tmdb:<id>`, `GET /api/v3/qualityprofile`, `GET /api/v3/rootfolder`, `POST /api/v3/movie` (body `tmdbId`, `title`, `qualityProfileId`, `rootFolderPath`, `monitored`, `addOptions.searchForMovie`), and for undo `GET /api/v3/movie/{id}`, `PUT /api/v3/movie/{id}` (`monitored=false`) and `DELETE /api/v3/movie/{id}`. Undo refuses when the film has a file (`hasFile` or `sizeOnDisk` above 0). Schema as in the Radarr v3 OpenAPI document (`/api/v3/openapi.json` on the running instance, Swagger at radarr.video/docs/api); the add body fields above are the ones Radarr requires. Verify against the running version when first enabling.

Prowlarr is only used to feed indexers to the other two.

## Subtitles (Bazarr)

Bazarr (loopback 6767, `bazarr.` sub-domain) watches Sonarr and Radarr and downloads subtitle files next to the video, which Jellyfin picks up. One-time setup in its UI (or via its API): Settings > Sonarr / Radarr (host `sonarr`/`radarr`, port, API key), Settings > Languages (a language profile, set as the default for series and movies), Settings > Providers (OpenSubtitles.com needs an account; free ones such as Podnapisi work without), and Settings > General > Security = Forms. Existing titles are picked up on the next sync; use Wanted > Search All to fetch missing subtitles at once.

## Memory budget

`mem_limit` totals 1.25 GB: Sonarr 384m, Radarr 384m, Prowlarr 256m, Bazarr 256m. Jellyfin (`compose.media.yaml`) adds up to 1536m on top, so enabling both needs about 2.5 GB headroom; check `docker stats` after enabling.

Gluetun's built-in PIA server list was stale (connections failed with `Host is unreachable`). The `gluetundata` volume holds a refreshed `servers.json` and `UPDATER_PERIOD=24h` keeps it fresh. To seed it on a new host: `docker run --rm -v homeserver_gluetundata:/gluetun qmcgaw/gluetun:v3.40.0 update -enduser -providers "private internet access"`.

## Reaching the UIs (Caddy sub-domains)

With `compose.https.yaml` enabled, Caddy serves the apps on sub-domains of `HOMESERVER_PUBLIC_HOST`: `requests.` (Jellyseerr), `jellyfin.`, `sonarr.`, `radarr.`, `prowlarr.`, `bazarr.`, `qbit.`, over HTTPS with one wildcard certificate. Every app must have its own login before this is used (Sonarr and Radarr: Settings > General > Authentication = Forms; qBittorrent: no subnet bypass, so Sonarr/Radarr store its credentials in their download client). The loopback ports stay available for SSH tunnels.
