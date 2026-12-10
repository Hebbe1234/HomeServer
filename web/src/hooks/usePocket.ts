import { fetchPocket, type Pocket } from "../api/pocket";
import { usePolled } from "./usePolled";

export const POCKET_POLL_MS = 10 * 60_000; // the forecast and the calendar change slowly

/** What to take along today, or null until the hub answers. */
export function usePocket(intervalMs: number = POCKET_POLL_MS): Pocket | null {
  return usePolled(fetchPocket, intervalMs);
}
