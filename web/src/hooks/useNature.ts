import { fetchNature, type Nature } from "../api/nature";
import { usePolled } from "./usePolled";

export const NATURE_POLL_MS = 60 * 60_000; // the source fetches once a day

/** The nature radar, or null until the hub answers. */
export function useNature(intervalMs: number = NATURE_POLL_MS): Nature | null {
  return usePolled(fetchNature, intervalMs);
}
