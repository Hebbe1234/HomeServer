# *arr calendar stack (Sonarr, Radarr, Prowlarr)

Optional overlay `compose.arr.yaml` (issue #846). It is not part of the default stack.

## Enable

In `/opt/homeserver/.env` add:

    COMPOSE_FILE=compose.yaml:compose.arr.yaml

Then deploy as usual. All three UIs listen on loopback only: Sonarr 8989, Radarr 7878, Prowlarr 9696. No indexers, lists or API keys are included; adding them is a manual step (issue #953).

## API keys

Each app generates its own key on first start. It is under Settings > General > Security in the UI, and in `/config/config.xml` inside the container (volumes `sonarrconfig`, `radarrconfig`, `prowlarrconfig`). The hub reads them from `/opt/homeserver/.env`; never commit them:

    HOMESERVER_SONARR_URL=http://host:8989
    HOMESERVER_SONARR_API_KEY=...
    HOMESERVER_RADARR_URL=http://host:7878
    HOMESERVER_RADARR_API_KEY=...

`ArrSource` (name `arr`, every 30 min) reads each configured service. Records: `calendar` per item (`sonarr:<id>`, state `arrived` when `hasFile`, else `upcoming`; window 7 days back to 14 ahead), and one `queue` and one `health` snapshot per service. Once a day (first run, then every 24 h) each service also yields `inventory` records, one per movie (Radarr) or series (Sonarr), id `radarr:<id>` / `sonarr:<id>`: `title`, `size_bytes` (`sizeOnDisk`, for series the sum over episode files), `added`, `tags` (tag ids), and `tmdb_id` / `imdb_id` / `tvdb_id` for joining. No file paths are stored. Without any URL and key the source status reads `unconfigured`; an unreachable service gets a `health` record with state `unreachable` and its error shows in the status, it never fails the run.

## Day line, film night and disk guard

`GET /arr` and the MCP tool `get_arr_shelf` report what landed in the last 24 h (`arrived`), releases in the next 7 days, the download queue size and the disk guard. The Day screen shows "New on your shelf: ..." only when something arrived. The guard fires when the host-metrics disk `HOMESERVER_ARR_MEDIA_PATH` (default `/data`, must be in `HOMESERVER_SERVER_HEALTH_DISK_PATHS`) is at or over `HOMESERVER_ARR_DISK_WARN_PERCENT` (default 85) and carries the runway's days-left estimate. Film night (`GET /film-night`) counts finished Radarr downloads as shelf films (matched to Jellyfin by TMDB id) and ranks cinema films that are also on the shelf first (`on_shelf`).

## Endpoints the hub uses (Sonarr/Radarr, header `X-Api-Key`)

- `GET /api/v3/calendar?start=&end=` upcoming episodes / releases
- `GET /api/v3/queue` current downloads
- `GET /api/v3/health` health warnings
- `GET /api/v3/movie` (Radarr) and `GET /api/v3/series` (Sonarr), daily, for the inventory

Prowlarr is only used to feed indexers to the other two.

## Memory budget

`mem_limit` totals 1 GB: Sonarr 384m, Radarr 384m, Prowlarr 256m. Jellyfin (`compose.media.yaml`) adds up to 1536m on top, so enabling both needs about 2.5 GB headroom; check `docker stats` after enabling.
