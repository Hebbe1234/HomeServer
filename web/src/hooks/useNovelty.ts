import { fetchNovelty, type Novelty } from "../api/novelty";
import { usePolled } from "./usePolled";

export const NOVELTY_POLL_MS = 6 * 60 * 60_000; // snapshots are written nightly

/** The rut detector, or null until the hub answers. */
export function useNovelty(intervalMs: number = NOVELTY_POLL_MS): Novelty | null {
  return usePolled(fetchNovelty, intervalMs);
}
