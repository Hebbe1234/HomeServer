export interface Series {
  title: string;
  year: number | null;
  status: string; // Simkl: plantowatch, watching, completed, hold or dropped
  rating: number | null; // 1-10
  watched_episodes: number | null;
  total_episodes: number | null;
  last_watched_at: string | null;
  imdb_id: string | null;
  tmdb_id: string | number | null;
}

const TIMEOUT_MS = 15_000;

/** Load the Simkl series lists (empty when the source is off). Rejects on failure. */
export async function fetchSeries(signal?: AbortSignal): Promise<Series[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/series", { signal: combined });
  if (response.status === 404) return [];
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body)) throw new Error("the hub's answer is not a series list");
  return body as Series[];
}
