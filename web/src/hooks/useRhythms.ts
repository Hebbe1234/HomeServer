import { fetchOverdueRhythms, type OverdueRhythm } from "../api/rhythms";
import { usePolled } from "./usePolled";

export const RHYTHMS_POLL_MS = 60 * 60_000;

/** The most overdue rhythms, or null until an answer arrives. */
export function useRhythms(intervalMs: number = RHYTHMS_POLL_MS): OverdueRhythm[] | null {
  return usePolled(fetchOverdueRhythms, intervalMs);
}
