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

`ArrSource` (name `arr`, every 30 min) reads each configured service. Records: `calendar` per item (`sonarr:<id>`, state `arrived` when `hasFile`, else `upcoming`; window 7 days back to 14 ahead), and one `queue` and one `health` snapshot per service. Without any URL and key the source status reads `unconfigured`; an unreachable service gets a `health` record with state `unreachable` and its error shows in the status, it never fails the run.

## Endpoints the hub uses (Sonarr/Radarr, header `X-Api-Key`)

- `GET /api/v3/calendar?start=&end=` upcoming episodes / releases
- `GET /api/v3/queue` current downloads
- `GET /api/v3/health` health warnings

Prowlarr is only used to feed indexers to the other two.

## Memory budget

`mem_limit` totals 1 GB: Sonarr 384m, Radarr 384m, Prowlarr 256m. Jellyfin (`compose.media.yaml`) adds up to 1536m on top, so enabling both needs about 2.5 GB headroom; check `docker stats` after enabling.
