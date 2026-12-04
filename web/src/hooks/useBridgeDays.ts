import { fetchBridgeDays, type BridgeDays } from "../api/bridgeDays";
import { usePolled } from "./usePolled";

export const BRIDGE_DAYS_POLL_MS = 6 * 60 * 60_000; // holidays and the calendar change slowly

/** The best bridge day within eight weeks, or null until the hub answers. */
export function useBridgeDays(intervalMs: number = BRIDGE_DAYS_POLL_MS): BridgeDays | null {
  return usePolled(fetchBridgeDays, intervalMs);
}
