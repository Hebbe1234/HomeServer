import { fetchEngagement, type Engagement } from "../api/uiEngagement";
import { usePolled } from "./usePolled";

export const ENGAGEMENT_POLL_MS = 60 * 60_000;

/** The latest engagement ranking (and note-budget flag), or null until one arrives. */
export function useEngagement(intervalMs: number = ENGAGEMENT_POLL_MS): Engagement | null {
  return usePolled(fetchEngagement, intervalMs);
}
