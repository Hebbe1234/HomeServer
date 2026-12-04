import { fetchFjord, type Fjord } from "../api/fjord";
import { usePolled } from "./usePolled";

export const FJORD_POLL_MS = 10 * 60_000; // the gauge reports every 10 minutes

/** The fjord pulse, or null until the hub answers. */
export function useFjord(intervalMs: number = FJORD_POLL_MS): Fjord | null {
  return usePolled(fetchFjord, intervalMs);
}
