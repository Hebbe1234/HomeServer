import { fetchHorizon, type Horizon } from "../api/horizon";
import { usePolled } from "./usePolled";

export const HORIZON_POLL_MS = 30 * 60_000;

/** The latest horizon, or null until one arrives. */
export function useHorizon(intervalMs: number = HORIZON_POLL_MS): Horizon | null {
  return usePolled(fetchHorizon, intervalMs);
}
