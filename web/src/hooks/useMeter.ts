import { fetchMeter, type Meter } from "../api/meter";
import { usePolled } from "./usePolled";

export const METER_POLL_MS = 60 * 60_000; // the meter data is daily

/** The electricity forecast, or null until the hub answers (and on errors). */
export function useMeter(intervalMs: number = METER_POLL_MS): Meter | null {
  return usePolled(fetchMeter, intervalMs);
}
