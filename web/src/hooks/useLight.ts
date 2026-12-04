import { fetchLight, type Light } from "../api/light";
import { usePolled } from "./usePolled";

export const LIGHT_POLL_MS = 15 * 60_000; // cloud forecast and calendar change slowly

/** Today's best daylight slot, or null until the hub answers. */
export function useLight(intervalMs: number = LIGHT_POLL_MS): Light | null {
  return usePolled(fetchLight, intervalMs);
}
