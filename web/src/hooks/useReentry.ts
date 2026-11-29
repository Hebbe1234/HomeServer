import { fetchReentry, type Reentry } from "../api/reentry";
import { usePolled } from "./usePolled";

export const REENTRY_POLL_MS = 30 * 60_000;

/** The latest re-entry state, or null until one arrives. */
export function useReentry(intervalMs: number = REENTRY_POLL_MS): Reentry | null {
  return usePolled(fetchReentry, intervalMs);
}
