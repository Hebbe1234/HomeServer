# *arr calendar stack (Sonarr, Radarr, Prowlarr)

Optional overlay `compose.arr.yaml` (issue #846). It is not part of the default stack.

## Enable

In `/opt/homeserver/.env` add:

    COMPOSE_FILE=compose.yaml:compose.arr.yaml

Then deploy as usual. All three UIs listen on loopback only: Sonarr 8989, Radarr 7878, Prowlarr 9696. No indexers, lists or API keys are included; adding them is a manual step (issue #953).

## API keys

Each app generates its own key on first start. It is under Settings > General > Security in the UI, and in `/config/config.xml` inside the container (volumes `sonarrconfig`, `radarrconfig`, `prowlarrconfig`). The hub reads them from `.env` once the ArrSource lands (#954); never commit them.

## Endpoints the hub uses (Sonarr/Radarr, header `X-Api-Key`)

- `GET /api/v3/calendar?start=&end=` upcoming episodes / releases
- `GET /api/v3/queue` current downloads
- `GET /api/v3/health` health warnings

Prowlarr is only used to feed indexers to the other two.

## Memory budget

`mem_limit` totals 1 GB: Sonarr 384m, Radarr 384m, Prowlarr 256m. Jellyfin (`compose.media.yaml`) adds up to 1536m on top, so enabling both needs about 2.5 GB headroom; check `docker stats` after enabling.
