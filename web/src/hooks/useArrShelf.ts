import { fetchArrShelf, type ArrShelf } from "../api/arrShelf";
import { usePolled } from "./usePolled";

export const ARR_SHELF_POLL_MS = 15 * 60_000; // the hub reads Sonarr and Radarr every 30 minutes

/** What arrived on the shelf lately, or null until it is known (also when not set up). */
export function useArrShelf(
  intervalMs: number = ARR_SHELF_POLL_MS,
): ArrShelf | null {
  return usePolled(fetchArrShelf, intervalMs);
}
