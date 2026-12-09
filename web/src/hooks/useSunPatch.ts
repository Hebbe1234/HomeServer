import { fetchSunPatch, type SunPatch } from "../api/sunPatch";
import { usePolled } from "./usePolled";

export const SUN_PATCH_POLL_MS = 15 * 60_000; // the forecast and the calendar change slowly

/** Today's sun patch line, or null until the hub answers. */
export function useSunPatch(intervalMs: number = SUN_PATCH_POLL_MS): SunPatch | null {
  return usePolled(fetchSunPatch, intervalMs);
}
