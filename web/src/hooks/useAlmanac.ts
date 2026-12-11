import { fetchAlmanac, type AlmanacItem } from "../api/almanac";
import { usePolled } from "./usePolled";

export const ALMANAC_POLL_MS = 60 * 60_000;

/** Admin dates due within 21 days, or null until they arrive. */
export function useAlmanac(intervalMs: number = ALMANAC_POLL_MS): AlmanacItem[] | null {
  return usePolled(fetchAlmanac, intervalMs);
}
