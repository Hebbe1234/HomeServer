# Night scribe spike (local LLM)

Part of #769, issue #777. Goal: find out whether a small local model (Ollama) can write gists of archived articles
overnight on the home server (Intel i5-6200U, no GPU) without hurting the rest of the stack. The overlay
`compose.llm.yaml` is optional; the default `compose.yaml` is unaffected, and `HOMESERVER_LLM_ENABLED` defaults to false.

## Start

In `.env`:

```
COMPOSE_FILE=compose.yaml:compose.llm.yaml
LLM_MEM_LIMIT=3g
```

```
docker compose config -q
docker compose up -d ollama
docker compose exec ollama ollama pull qwen2.5:3b     # default model; try others by name
```

The model lives in the `ollamamodels` volume. The API listens on `127.0.0.1:11434` only.

## Measure

Use 10 Danish and 10 English articles from the Instapaper archive (`<id>.txt` in `HOMESERVER_ARCHIVE_DIR`). Put
the Danish ones and the English ones in two scratch directories (symlinks are fine), then:

1. Start Jellyfin (`compose.media.yaml`) and Grafana, as they would be at night. In another terminal:
   `watch -n 2 'docker stats --no-stream'` and note the peak MEM USAGE of `ollama`.
2. `deploy/llm-spike.sh -n 10 -d /path/to/danish`, then the same for `/path/to/english`.
   It prints seconds per article and the mean. Add `-m <model>` to compare models.
3. Read every gist next to its article and score it (see below).
4. Host view: `uptime` and `docker stats --no-stream db app` to see whether the rest of the stack was disturbed.

Record: model, peak RAM, mean seconds per article (Danish, English), and the scores.

## Go/no-go checklist

- [ ] Peak RAM of `ollama` stays below `LLM_MEM_LIMIT` (no OOM kill in `docker compose logs ollama` / `dmesg`).
- [ ] With Jellyfin and Grafana running, the host does not swap and `db`/`app` stay healthy.
- [ ] Mean time per article times `HOMESERVER_LLM_MAX_PER_NIGHT` (default 50) fits in the night window.
- [ ] Quality accepted by the owner: Danish and English gists are faithful, in the article's language, no invented facts
      (for example at least 8 of 10 per language rated fine).

Go: all four ticked. No-go: remove `compose.llm.yaml` from `COMPOSE_FILE` and `docker compose down ollama`;
`docker volume rm` the models volume to free disk.

## Settings

`HOMESERVER_LLM_ENABLED` (false), `HOMESERVER_LLM_BASE_URL` (`http://ollama:11434`), `HOMESERVER_LLM_MODEL`
(`qwen2.5:3b`), `HOMESERVER_LLM_GIST_HOUR_UTC` (4), `HOMESERVER_LLM_MAX_PER_NIGHT` (50). Nothing reads them yet; the
spike only measures.
