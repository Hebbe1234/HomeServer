// Types mirror the hub's GET /media (src/homeserver/api/media.py).

export interface MediaItem {
  id: string;
  kind: "movie" | "series";
  title: string;
  year: number | null;
  genres: string[];
  overview: string | null;
  runtime_min: number | null;
  rating: number | null;
  official_rating: string | null;
  has_poster: boolean;
  added: string | null;
}

export interface MediaShelves {
  hero: MediaItem | null;
  recent: MediaItem[];
  genres: { genre: string; items: MediaItem[] }[];
  items: MediaItem[];
  total: number;
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

export function posterUrl(id: string): string {
  return `/media/${encodeURIComponent(id)}/poster`;
}

/** The media shelves, or null when nothing is stored yet (404). Rejects on any other failure. */
export async function fetchMedia(signal?: AbortSignal): Promise<MediaShelves | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const res = await fetch("/media", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`media request failed: ${res.status}`);
  return (await res.json()) as MediaShelves;
}
