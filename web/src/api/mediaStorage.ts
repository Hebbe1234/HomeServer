// Types mirror the hub's GET /media/storage (src/homeserver/api/media.py).

export interface SeasonSize {
  /** 0 is Specials; null when Jellyfin does not say. */
  number: number | null;
  size_bytes: number;
  episodes: number;
}

export interface StoredItem {
  id: string;
  kind: "movie" | "series";
  title: string;
  year: number | null;
  size_bytes: number;
  seasons: SeasonSize[];
}

export interface MediaStorage {
  /** Biggest first. */
  items: StoredItem[];
  movies_bytes: number;
  series_bytes: number;
  disk: { total_bytes: number; used_bytes: number; free_bytes: number } | null;
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

/** What takes up space, or null when nothing is stored yet (404). Rejects on any other failure. */
export async function fetchMediaStorage(signal?: AbortSignal): Promise<MediaStorage | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const res = await fetch("/media/storage", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`media storage request failed: ${res.status}`);
  return (await res.json()) as MediaStorage;
}
