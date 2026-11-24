import { fetchBrief, type Brief } from "../api/brief";
import { usePolled } from "./usePolled";

export const BRIEF_POLL_MS = 15 * 60_000;

/** The latest good daily brief, or null until one arrives. */
export function useBrief(intervalMs: number = BRIEF_POLL_MS): Brief | null {
  return usePolled(fetchBrief, intervalMs);
}
