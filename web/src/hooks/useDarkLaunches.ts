import { fetchDarkLaunches, type DarkLaunches } from "../api/darkLaunches";
import { usePolled } from "./usePolled";

export const DARK_LAUNCHES_POLL_MS = 60 * 60_000;

/** The built-but-not-running list; null until it arrives (or with an old hub). */
export function useDarkLaunches(intervalMs: number = DARK_LAUNCHES_POLL_MS): DarkLaunches | null {
  return usePolled(fetchDarkLaunches, intervalMs);
}
