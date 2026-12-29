// The hub data the media sections share: one request and one poll each, however many sections read it.
import { useEffect, useMemo, useSyncExternalStore } from "react";

import { fetchFilms } from "../../api/films";
import { fetchMedia, type MediaShelves } from "../../api/media";
import { fetchMediaStorage } from "../../api/mediaStorage";
import { fetchSeries } from "../../api/series";
import { fetchStreamingNow } from "../../api/streaming";
import { diaryEntries, seriesRows, streamingEntries, watchlistEntries } from "../../components/media/filmEntries";

/** The library, lists and sizes are synced a few times a day at most; a visit also asks. */
export const MEDIA_POLL_MS = 60 * 60_000;

export interface Loaded<T> {
  /** The hub has answered or failed. */
  loaded: boolean;
  /** Failed with nothing to show. */
  failed: boolean;
  value: T | null;
}

const EMPTY: Loaded<never> = { loaded: false, failed: false, value: null };
const noSubscribe = () => () => {};

/**
 * One request and one poll for all who read it, running only while someone does. The answer is kept
 * while a reader or a holder (the Media page, during a visit) is there, then dropped.
 */
function store<T>(request: (signal: AbortSignal) => Promise<T>) {
  let state: Loaded<T> = EMPTY;
  let askedAt = 0;
  let controller: AbortController | null = null;
  let timer: ReturnType<typeof setInterval> | undefined;
  let holders = 0;
  /** Changes on their way to the hub: an answer from before they end may not know of them. */
  let writes = 0;
  const listeners = new Set<() => void>();

  const publish = (next: Loaded<T>) => {
    state = next;
    listeners.forEach((listener) => listener());
  };

  /** `strict`: a failure replaces the answer we have, as after a change. */
  const load = (strict = false) => {
    // The next poll after the change asks.
    if (writes > 0) return;
    controller?.abort();
    const mine = new AbortController();
    controller = mine;
    askedAt = Date.now();
    request(mine.signal).then(
      (value) => {
        if (mine.signal.aborted) return;
        controller = null;
        publish({ loaded: true, failed: false, value });
      },
      () => {
        if (mine.signal.aborted) return;
        controller = null;
        if (strict || state.value === null) publish({ loaded: true, failed: true, value: null });
      },
    );
  };

  const onVisible = () => {
    if (document.visibilityState === "visible") load();
  };

  const release = () => {
    if (listeners.size > 0 || holders > 0) return;
    controller?.abort();
    controller = null;
    state = EMPTY;
  };

  const subscribe = (listener: () => void) => {
    listeners.add(listener);
    if (listeners.size === 1) {
      const due = !state.loaded || state.failed || Date.now() - askedAt >= MEDIA_POLL_MS;
      if (due && !controller) load();
      timer = setInterval(load, MEDIA_POLL_MS);
      document.addEventListener("visibilitychange", onVisible);
    }
    return () => {
      listeners.delete(listener);
      if (listeners.size > 0) return;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      release();
    };
  };

  return {
    /** `enabled` false: asks nothing and knows nothing. */
    use(enabled = true): Loaded<T> {
      return useSyncExternalStore(enabled ? subscribe : noSubscribe, () => (enabled ? state : EMPTY));
    },
    /** Keeps the answer while mounted, without asking for it. */
    useHold(): void {
      useEffect(() => {
        holders += 1;
        return () => {
          holders -= 1;
          release();
        };
      }, []);
    },
    /** Shows a change at once; an answer asked for before it is dropped. */
    change(apply: (value: T) => T): void {
      if (state.value === null) return;
      controller?.abort();
      controller = null;
      publish({ ...state, value: apply(state.value) });
    },
    reload: () => load(true),
    /** While `request` changes the hub, nothing asked for is shown; what was under way is dropped. */
    write<R>(request: Promise<R>): Promise<R> {
      writes += 1;
      controller?.abort();
      controller = null;
      return request.finally(() => {
        writes -= 1;
        // Someone who came back meanwhile was told nothing: ask for them now.
        if (writes === 0 && listeners.size > 0 && !state.loaded) load();
      });
    },
  };
}

export const mediaStore = store<MediaShelves | null>(fetchMedia);
export const filmsStore = store(fetchFilms);
export const seriesStore = store(fetchSeries);
export const streamingStore = store(fetchStreamingNow);
export const storageStore = store(fetchMediaStorage);

/** The whole library; `media` is null when nothing is stored yet or the hub is unreachable. */
export function useMedia() {
  const { loaded, failed, value } = mediaStore.use();
  return { loaded, failed, media: value };
}

/** What is on the server of one kind, newest first. */
export function useLocal(kind: "movie" | "series") {
  const state = useMedia();
  const items = useMemo(
    () =>
      (state.media?.items ?? [])
        .filter((i) => i.kind === kind)
        .sort((a, b) => (b.added ?? "").localeCompare(a.added ?? "")),
    [state.media, kind],
  );
  return { ...state, items };
}

/** The Letterboxd lists. */
export function useFilms(enabled = true) {
  const { failed, value: films } = filmsStore.use(enabled);
  const watchlist = useMemo(() => (films ? watchlistEntries(films) : []), [films]);
  const diary = useMemo(() => (films ? diaryEntries(films) : []), [films]);
  return { films, failed, watchlist, diary };
}

/** What newly streams; empty while the report is out of date. A failure just leaves it out. */
export function useStreaming(enabled = true) {
  const { value: streaming } = streamingStore.use(enabled);
  const arrived = useMemo(
    () => (streaming && !streaming.stale ? streamingEntries(streaming.films) : []),
    [streaming],
  );
  return { streaming, arrived };
}

/** The Simkl series lists as rows. */
export function useSeries(enabled = true) {
  const { failed, value } = seriesStore.use(enabled);
  const rows = useMemo(() => seriesRows(value ?? []), [value]);
  return { rows, failed };
}

/** Keeps what has been loaded while the Media page is open, also on a view that does not show it. */
export function useHoldMedia(): void {
  mediaStore.useHold();
  filmsStore.useHold();
  seriesStore.useHold();
  streamingStore.useHold();
}

/** Said over library data the hub has not refreshed. */
export const LIBRARY_STALE = "This data is out of date.";
