import { fetchStreamingNow, type StreamingNow } from "../api/streaming";
import { usePolled } from "./usePolled";

export const STREAMING_POLL_MS = 60 * 60_000; // the hub refreshes it once a day

/** Watchlist films that just arrived on my services, or null until they are loaded. */
export function useStreamingNow(intervalMs: number = STREAMING_POLL_MS): StreamingNow | null {
  return usePolled(fetchStreamingNow, intervalMs);
}
