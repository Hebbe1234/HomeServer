import { fetchDetours, type Detour } from "../api/detour";
import { usePolled } from "./usePolled";

export const DETOURS_POLL_MS = 30 * 60_000; // the hub looks the detours up once an afternoon

/** Today's cheap detours, or null until the hub answers. */
export function useDetours(intervalMs: number = DETOURS_POLL_MS): Detour[] | null {
  return usePolled(fetchDetours, intervalMs);
}
