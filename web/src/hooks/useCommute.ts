import { fetchCommute, type Commute } from "../api/commute";
import { usePolled } from "./usePolled";

export const COMMUTE_POLL_MS = 5 * 60_000; // the hub samples every 5 minutes in the rush windows

/** The latest good commute report, or null until one arrives (also when there is none yet). */
export function useCommute(intervalMs: number = COMMUTE_POLL_MS): Commute | null {
  return usePolled(fetchCommute, intervalMs);
}
