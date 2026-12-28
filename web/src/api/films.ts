// Types mirror the hub's GET /films (src/homeserver/api/films.py). Dates are plain YYYY-MM-DD.

export interface Film {
  title: string;
  year: number | null;
  rating: number | null;
  rewatch: boolean;
  watched: string;
  link: string;
  tmdb_id?: number | null; // for the poster
  ark_url?: string; // the local (Ark) article, present only when Ark is on
}

export interface WatchlistFilm {
  title: string;
  year: number | null;
  link: string;
  services: string[]; // my services carrying it
  other_services: string[];
  checked: boolean; // false: the streaming radar has no fresh answer for it
  on_shelf: boolean;
  in_radarr: boolean;
  tmdb_id?: number | null;
}

export interface Films {
  watchlist?: WatchlistFilm[];
  can_add?: boolean;
  films: Film[];
  monthly_counts: { month: number; count: number }[];
  year: number;
  average_rating: number | null;
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

function isFilms(value: unknown): value is Films {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.films) &&
    Array.isArray(v.monthly_counts) &&
    typeof v.year === "number" &&
    typeof v.as_of === "string"
  );
}

/** Load the Letterboxd diary, or null when nothing is stored yet (404). Rejects on any other failure. */
export async function fetchFilms(signal?: AbortSignal): Promise<Films | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/films?days=365", { signal: combined });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isFilms(body)) throw new Error("the hub's answer is not a film diary");
  return body;
}

/** Add one watchlist film to Radarr. Rejects with the hub's reason on failure. */
export async function addToRadarr(link: string): Promise<void> {
  const response = await fetch("/films/watchlist/add", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ link }),
  });
  if (response.ok) return;
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  throw new Error(typeof body?.detail === "string" ? body.detail : `the hub answered HTTP ${response.status}`);
}
