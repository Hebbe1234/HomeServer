import { fetchFreshAir, type FreshAir } from "../api/freshAir";
import { usePolled } from "./usePolled";

export const FRESH_AIR_POLL_MS = 15 * 60_000; // presence and forecast change slowly

/** The latest fresh-air suggestion, or null until one arrives. */
export function useFreshAir(intervalMs: number = FRESH_AIR_POLL_MS): FreshAir | null {
  return usePolled(fetchFreshAir, intervalMs);
}
