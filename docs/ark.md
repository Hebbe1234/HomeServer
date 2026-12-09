# Ark: offline Wikipedia

Ark is an offline copy of Wikipedia and Wiktionary served by `kiwix-serve` on the hub, so lookups work without the internet and without tracking. It is an optional stack, off by default.

## Enable it

1. Create the zim directory once and fetch the files:
   ```
   sudo install -d -m 755 /opt/homeserver-ark
   sudo ARK_ZIM_DIR=/opt/homeserver-ark bash deploy/ark-fetch.sh
   ```
2. In `.env`: `COMPOSE_FILE=compose.yaml:compose.kiwix.yaml` (append to your existing list), then deploy as usual.
3. Optionally set `HOMESERVER_ARK_URL=http://kiwix:8080` so the app knows Ark is on. Blank (the default) means Ark is off.

kiwix-serve listens on `127.0.0.1:8085` (`ARK_HOST`, `ARK_PORT`). The zim volume is mounted read-only; memory is capped by `ARK_MEM_LIMIT` (default 1g); logs rotate (3 x 10 MB); `restart: unless-stopped`. The image is pinned (`KIWIX_IMAGE_TAG`, default 3.7.0).

## Which files

`ARK_ZIMS` in `.env` lists the zim file names, space separated. Default: `wikipedia_da_all_maxi_2025-01.zim wiktionary_da_all_maxi_2025-01.zim`. Both the compose file and `deploy/ark-fetch.sh` read it. Check the current file names at https://download.kiwix.org/zim/wikipedia/ and https://download.kiwix.org/zim/wiktionary/ (the date in the name changes each month; old ones disappear from the mirror).

## Disk and RAM

Rough numbers (check the mirror listing for the exact size): Danish Wikipedia maxi about 3 GB, Danish Wiktionary maxi under 0.5 GB, English Wikipedia maxi about 110 GB (`nopic` about 50 GB, `mini` under 5 GB). kiwix-serve memory-maps the files and stays well under 1 GB of resident memory for the Danish set; the 1g cap is enough, raise `ARK_MEM_LIMIT` for English. Keep the zim directory out of the database backup (`deploy/backup.sh` does not touch it).

## Add English Wikipedia

Add the name to `ARK_ZIMS`, for example `wikipedia_en_all_nopic_2025-01.zim` (the `nopic` variant saves a lot of disk), make sure the disk has room, run `deploy/ark-fetch.sh` and restart the stack (`docker compose up -d kiwix`).

## How the download is verified

`deploy/ark-fetch.sh` downloads each file to a temporary name inside the zim directory, reads the sha256 from the `.sha256` file next to it on the mirror and renames the download into place only when the checksum matches. A bad download, a missing checksum or a failed transfer leaves the installed zim untouched and the script exits non-zero. A file that already matches the published checksum is not downloaded again. `ARK_MIRROR` (default `https://download.kiwix.org/zim`) can point at a closer mirror.

## Monthly update chore

Kiwix publishes new zims monthly. Once a month: bump the dates in `ARK_ZIMS`, run `deploy/ark-fetch.sh`, restart kiwix (`docker compose up -d kiwix`), then delete the old zim files by hand once the new ones serve correctly. Keep room for old and new at the same time.
