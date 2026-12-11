import { fetchShelfTrim, type ShelfTrim } from "../api/shelfTrim";
import { usePolled } from "./usePolled";

export const SHELF_TRIM_POLL_MS = 15 * 60_000;

/** The titles worth removing, or null until known (also when the arr source is not set up). */
export function useShelfTrim(intervalMs: number = SHELF_TRIM_POLL_MS): ShelfTrim | null {
  return usePolled(fetchShelfTrim, intervalMs);
}
