# Jellyfin spike

Part of #574. Goal: find out whether a Jellyfin server fits on the home server (Intel i5-6200U, Quick Sync) without hurting the
rest of the stack. The overlay `compose.media.yaml` is optional; the default `compose.yaml` is unaffected.

## Start

Put a short 1080p H.264 test file (a few minutes is enough) in a directory, then in `.env`:

```
MEDIA_DIR=/path/to/media
COMPOSE_FILE=compose.yaml:compose.media.yaml
```

```
docker compose config -q                 # validates
docker compose up -d jellyfin
docker compose exec jellyfin ls -l /dev/dri   # renderD128 must be visible
```

Open `http://127.0.0.1:8096` (or tunnel to it), run the setup wizard, add `/media` as a library.
Under Dashboard > Playback > Transcoding choose **Intel QuickSync (QSV)** (or VAAPI), enable hardware decoding for H.264,
and tick "Enable hardware encoding". The media mount is writable (so deleting an item in the UI works); the config lives in the `jellyfinconfig` volume.

## Measure

1. Baseline with Jellyfin idle (no client):
   `docker stats --no-stream`
2. Start one 1080p H.264 stream from a client that forces a transcode (set the client quality below the source bitrate,
   e.g. 4 Mbps 720p). Let it run two minutes, then:
   `docker stats --no-stream`
3. Confirm the transcode is hardware assisted: Dashboard > Activity > the playing session shows "Transcoding", and
   `docker compose logs jellyfin | grep -i -E 'qsv|vaapi'` shows the hardware codec in the ffmpeg command line.
   Optionally `sudo intel_gpu_top` on the host shows the Video engine busy.
4. Repeat step 2 with a direct play stream (client quality = original) for the comparison row.
5. Host view: `uptime` and `docker stats --no-stream db app` to see whether the rest of the stack was disturbed.

Note: the i5-6200U (Skylake) hardware-decodes H.264 and 8-bit HEVC, but **not 10-bit HEVC**. A 10-bit HEVC file
falls back to software decode and will pin the CPU; test it once to document the cost, but do not size for it.

## Results table

| Scenario                         | Transcode (on/off) | HW accel used | Jellyfin CPU % | Jellyfin RAM | Host load (uptime) | Notes |
|----------------------------------|--------------------|---------------|----------------|--------------|--------------------|-------|
| Idle                             | off                | n/a           |                |              |                    |       |
| 1080p H.264, direct play         | off                | n/a           |                |              |                    |       |
| 1080p H.264 to 720p, Quick Sync  | on                 | yes           |                |              |                    |       |
| 1080p H.264 to 720p, software    | on                 | no            |                |              |                    |       |
| 10-bit HEVC (optional)           | on                 | no            |                |              |                    |       |

## Go / no-go checklist

- [ ] Idle RAM stays below the `mem_limit` (default 1536m, override with `JELLYFIN_MEM_LIMIT`) with headroom.
- [ ] One hardware transcode of 1080p H.264 keeps Jellyfin CPU below about 100% of one core (`docker stats` shows 100% = 1 core).
- [ ] Software transcode is understood as the fallback cost and is acceptable for occasional use.
- [ ] `db` and `app` stay healthy during the stream (no restarts, page loads still fast).
- [ ] Nothing is published beyond the loopback/LAN bind.
- [ ] Remaining host RAM after Jellyfin is enough for the planned *arr services.

Decision: go / no-go, with the filled table, goes in a comment on #574. To tear down: `docker compose rm -sf jellyfin`
and remove `compose.media.yaml` from `COMPOSE_FILE`.
