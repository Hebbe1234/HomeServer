// Types mirror the hub's GET /film-night (src/homeserver/api/film_night.py).

export interface FilmNightItem {
  title: string;
  year: number | null;
  source: "cinema" | "shelf";
  seen: boolean;
  venue: string | null;
  start: string | null;
  url: string | null;
}

export interface FilmNight {
  cinema_on_watchlist: FilmNightItem[];
  shelf_on_watchlist: FilmNightItem[];
  shelf_other: FilmNightItem[];
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

function isFilmNight(value: unknown): value is FilmNight {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.cinema_on_watchlist) &&
    Array.isArray(v.shelf_on_watchlist) &&
    Array.isArray(v.shelf_other) &&
    typeof v.as_of === "string" &&
    typeof v.stale === "boolean"
  );
}

/** Load the film night ideas. Rejects on any failure (a 404 means no film data yet). */
export async function fetchFilmNight(signal?: AbortSignal): Promise<FilmNight> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/film-night", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isFilmNight(body)) throw new Error("the hub's answer is not a film night report");
  return body;
}
