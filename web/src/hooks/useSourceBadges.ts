import { fetchSourceBadges, type SourceBadge } from "../api/sourceBadges";
import { usePolled } from "./usePolled";

export const BADGES_POLL_MS = 5 * 60_000;

/** The latest good badge list, or null until one arrives (a failed request keeps the row hidden). */
export function useSourceBadges(intervalMs: number = BADGES_POLL_MS): SourceBadge[] | null {
  return usePolled(fetchSourceBadges, intervalMs);
}
