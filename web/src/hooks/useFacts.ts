import { fetchFacts, type Facts } from "../api/facts";
import { usePolled } from "./usePolled";

export const FACTS_POLL_MS = 60 * 60_000;

/** The latest facts ledger, or null until one arrives. */
export function useFacts(intervalMs: number = FACTS_POLL_MS): Facts | null {
  return usePolled(fetchFacts, intervalMs);
}
