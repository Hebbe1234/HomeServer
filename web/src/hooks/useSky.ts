import { fetchSky, type SkyTonight } from "../api/sky";
import { usePolled } from "./usePolled";

export const SKY_POLL_MS = 30 * 60_000; // Kp and cloud forecasts change slowly

/** Tonight's sky, or null until one arrives or when there is nothing to show. */
export function useSky(intervalMs: number = SKY_POLL_MS): SkyTonight | null {
  return usePolled(fetchSky, intervalMs);
}
