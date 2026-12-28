// Types mirror the hub's GET /streaming/now (src/homeserver/api/streaming.py).

import type { WatchLink } from "./films";

export interface StreamingFilm {
  title: string;
  year: number | null;
  link: string;
  available_since: string;
  services: string[];
  tmdb_id?: number | null;
  genres?: string[];
  watch?: WatchLink[];
}

export interface StreamingNow {
  films: StreamingFilm[];
  /** Required wherever the data is shown (TMDB terms, provider data from JustWatch). */
  attribution: string;
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

function isStreamingNow(value: unknown): value is StreamingNow {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.films) &&
    typeof v.attribution === "string" &&
    typeof v.as_of === "string" &&
    typeof v.stale === "boolean"
  );
}

/** Load the watchlist films that recently arrived on my services. Rejects on any failure. */
export async function fetchStreamingNow(signal?: AbortSignal): Promise<StreamingNow> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/streaming/now", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isStreamingNow(body)) throw new Error("the hub's answer is not a streaming report");
  return body;
}
