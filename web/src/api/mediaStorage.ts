// Types mirror the hub's GET /media/storage (src/homeserver/api/media.py).

export interface SeasonSize {
  /** 0 is Specials; null when Jellyfin does not say. */
  number: number | null;
  size_bytes: number;
  episodes: number;
  marked: boolean;
}

export interface StoredItem {
  id: string;
  kind: "movie" | "series";
  title: string;
  year: number | null;
  size_bytes: number;
  seasons: SeasonSize[];
  marked: boolean;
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
const DELETE_TIMEOUT_MS = 120_000;

/** What takes up space, or null when nothing is stored yet (404). Rejects on any other failure. */
export async function fetchMediaStorage(signal?: AbortSignal): Promise<MediaStorage | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const res = await fetch("/media/storage", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`media storage request failed: ${res.status}`);
  return (await res.json()) as MediaStorage;
}

/** A whole title (season null) or one season of a series. */
export interface MarkRef {
  id: string;
  season: number | null;
}

export async function setMarked({ id, season }: MarkRef, marked: boolean): Promise<void> {
  const query = season === null ? "" : `?season=${season}`;
  const res = await fetch(`/media/marks/${encodeURIComponent(id)}${query}`, {
    method: marked ? "PUT" : "DELETE",
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!res.ok) throw new Error(`mark request failed: ${res.status}`);
}

export interface DeleteResult {
  deleted: MarkRef[];
  failed: { title: string; reason: string }[];
}

/** Permanently delete these marked titles or seasons and their files. Each one succeeds or fails on its own. */
export async function deleteMarked(items: MarkRef[]): Promise<DeleteResult> {
  const res = await fetch("/media/marks/delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ items, confirm: true }),
    signal: AbortSignal.timeout(DELETE_TIMEOUT_MS),
  });
  if (!res.ok) throw new Error(`delete request failed: ${res.status}`);
  return (await res.json()) as DeleteResult;
}
